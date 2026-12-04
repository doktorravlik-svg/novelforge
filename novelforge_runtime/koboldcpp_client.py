"""Local KoboldCPP OpenAI-compatible Chat Completions client with cancellation."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request


class KoboldCPPError(RuntimeError):
    pass


class GenerationCancelled(KoboldCPPError):
    """Raised when a generation is cancelled by its caller."""
    pass


class KoboldCPPClient:
    def __init__(self, base_url="http://127.0.0.1:5001/v1", timeout=600,
                 connect_timeout=10, read_timeout=180, diagnostics=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.connect_timeout = max(0.1, float(connect_timeout))
        self.read_timeout = max(0.1, float(read_timeout))
        self.diagnostics = diagnostics
        self._active_lock = threading.Lock()
        self._active = {}

    @staticmethod
    def _content(data):
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise KoboldCPPError("KoboldCPP response has no choices[0].message.content") from exc
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(part.get("text", "") for part in content
                           if isinstance(part, dict) and part.get("type") in ("text", "output_text"))
        raise KoboldCPPError("Unsupported Chat Completions content type")

    def health(self):
        request = urllib.request.Request(self.base_url + "/models", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=min(self.connect_timeout, 15)) as response:
                data = json.loads(response.read().decode("utf-8"))
            return {"ok": True, "models": data.get("data", [])}
        except Exception as exc:
            return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}

    def cancel(self, request_uid):
        """Signal cancellation and close an active response to interrupt a blocked read."""
        with self._active_lock:
            active = self._active.get(request_uid)
            if active is None:
                return False
            event, response = active
            event.set()
        if response is not None:
            try:
                sock = response.fp.raw._sock
                sock.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError):
                pass
            try:
                response.close()
            except Exception:
                pass
        return True

    @staticmethod
    def _check_cancel(event):
        if event.is_set():
            raise GenerationCancelled("generation cancelled by caller")

    @staticmethod
    def _read_response(response, cancel_event):
        chunks = []
        reader = getattr(response, "read1", None)
        if reader is None:
            KoboldCPPClient._check_cancel(cancel_event)
            return response.read()
        while True:
            KoboldCPPClient._check_cancel(cancel_event)
            chunk = reader(65536)
            if not chunk:
                break
            chunks.append(chunk)
        KoboldCPPClient._check_cancel(cancel_event)
        return b"".join(chunks)

    def chat(self, messages, model, profile=None, stream=False, on_update=None,
             cancel_event=None, request_uid=None):
        started_at = time.monotonic()
        def diagnostic(event, **fields):
            if self.diagnostics is not None:
                fields.setdefault("request_uid", request_uid)
                fields.setdefault("endpoint", self.base_url)
                fields.setdefault("model", model)
                fields.setdefault("elapsed_ms", int((time.monotonic() - started_at) * 1000))
                self.diagnostics.record(event, **fields)
        diagnostic("generation_started")
        profile = dict(profile or {})
        payload = {"model": model, "messages": messages, "stream": bool(stream)}
        allowed = {
            "temperature", "top_p", "top_k", "min_p", "max_tokens",
            "presence_penalty", "frequency_penalty", "repetition_penalty",
            "rep_pen", "rep_pen_range", "dry_multiplier", "dry_base",
            "dry_allowed_length", "dry_penalty_last_n", "reasoning_effort", "stop", "seed",
        }
        payload.update({key: value for key, value in profile.items()
                        if key in allowed and value is not None})
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Accept": "text/event-stream" if stream else "application/json"},
            method="POST")
        event = cancel_event or threading.Event()
        if request_uid is not None:
            with self._active_lock:
                if request_uid in self._active:
                    raise KoboldCPPError("duplicate active request_uid")
                self._active[request_uid] = (event, None)
        response = None
        try:
            self._check_cancel(event)
            response = urllib.request.urlopen(request, timeout=min(self.timeout, self.connect_timeout))
            if request_uid is not None:
                with self._active_lock:
                    if event.is_set():
                        response.close()
                        raise GenerationCancelled("generation cancelled while connecting")
                    self._active[request_uid] = (event, response)
            try:
                response.fp.raw._sock.settimeout(min(self.read_timeout, self.timeout))
            except (AttributeError, OSError):
                pass
            if not stream:
                try:
                    raw = self._read_response(response, event)
                except socket.timeout as exc:
                    raise KoboldCPPError("KoboldCPP response stalled (read timeout: %s seconds)" %
                                         self.read_timeout) from exc
                result = self._content(json.loads(raw.decode("utf-8")))
                diagnostic("generation_completed")
                return result
            accumulated = []
            try:
                for raw_line in response:
                    self._check_cancel(event)
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue
                    data_text = line[5:].strip()
                    if data_text == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_text)
                    except json.JSONDecodeError as exc:
                        raise KoboldCPPError("Invalid SSE JSON chunk: %s" % exc) from exc
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content", "")
                    if isinstance(piece, list):
                        piece = "".join(p.get("text", "") for p in piece if isinstance(p, dict))
                    if piece:
                        accumulated.append(piece)
                        if on_update:
                            on_update("".join(accumulated))
            except socket.timeout as exc:
                if event.is_set():
                    raise GenerationCancelled("generation cancelled by caller") from exc
                raise KoboldCPPError("KoboldCPP stream stalled (read timeout: %s seconds)" %
                                     self.read_timeout) from exc
            self._check_cancel(event)
            result = "".join(accumulated)
            diagnostic("generation_completed")
            return result
        except GenerationCancelled:
            diagnostic("generation_cancelled", cancelled=True, error_type="GenerationCancelled")
            raise
        except urllib.error.HTTPError as exc:
            diagnostic("generation_failed", http_status=exc.code, error_type="HTTPError")
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:2000]
            except Exception:
                detail = str(exc)
            raise KoboldCPPError("KoboldCPP HTTP %s: %s" % (exc.code, detail)) from exc
        except urllib.error.URLError as exc:
            diagnostic("generation_failed", error_type="URLError", cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled while connecting") from exc
            raise KoboldCPPError("Cannot connect to KoboldCPP at %s: %s" % (self.base_url, exc)) from exc
        except socket.timeout as exc:
            diagnostic("generation_failed", error_type="TimeoutError", cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled by caller") from exc
            raise KoboldCPPError("KoboldCPP connection/read timed out") from exc
        except (OSError, ValueError) as exc:
            diagnostic("generation_failed", error_type=type(exc).__name__, cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled by caller") from exc
            raise KoboldCPPError("KoboldCPP response failed: %s" % exc) from exc
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            if request_uid is not None:
                with self._active_lock:
                    self._active.pop(request_uid, None)
