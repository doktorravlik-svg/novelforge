"""Provider-neutral OpenAI-compatible Chat Completions client with cancellation."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit


class ProviderError(RuntimeError):
    """Provider transport or response error."""


KoboldCPPError = ProviderError  # backwards-compatible exception alias


class GenerationCancelled(ProviderError):
    """Raised when a generation is cancelled by its caller."""
    pass


class OpenAICompatibleClient:
    def __init__(self, base_url, timeout=600, connect_timeout=10, read_timeout=180,
                 diagnostics=None, provider_name="openai_compatible", api_key=None,
                 extra_headers=None, native_parameters=False, chat_path="/chat/completions",
                 models_path="/models"):
        if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
            raise ValueError("provider base_url must be an HTTP(S) URL")
        self.base_url = base_url.rstrip("/")
        self.provider_name = str(provider_name)
        self.api_key = api_key
        self.extra_headers = dict(extra_headers or {})
        self.native_parameters = bool(native_parameters)
        self.chat_path = "/" + str(chat_path).lstrip("/")
        self.models_path = "/" + str(models_path).lstrip("/")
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
            raise ProviderError("OpenAI-compatible response has no choices[0].message.content") from exc
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(part.get("text", "") for part in content
                           if isinstance(part, dict) and part.get("type") in ("text", "output_text"))
        raise ProviderError("Unsupported Chat Completions content type")

    def health(self):
        started_at = time.monotonic()
        headers = dict(self.extra_headers)
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = urllib.request.Request(self.base_url + self.models_path, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=min(self.connect_timeout, 15)) as response:
                data = json.loads(response.read().decode("utf-8"))
                http_status = getattr(response, "status", 200)
            if self.diagnostics is not None:
                self.diagnostics.record("provider_health_passed", provider=self.provider_name,
                    endpoint=self.base_url, elapsed_ms=int((time.monotonic() - started_at) * 1000),
                    http_status=http_status, result_kind="models_available")
            return {"ok": True, "models": data.get("data", [])}
        except Exception as exc:
            if self.diagnostics is not None:
                self.diagnostics.record("provider_health_failed", provider=self.provider_name,
                    endpoint=self.base_url, elapsed_ms=int((time.monotonic() - started_at) * 1000),
                    http_status=getattr(exc, "code", None), error_type=type(exc).__name__)
            return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}

    def cancel(self, request_uid):
        """Signal cancellation and shut down the active socket to interrupt a blocked read.

        The request-owning thread closes the HTTPResponse in its finally block. Closing
        the response here as well can race with its iterator and produce AttributeError,
        which is caught and converted to GenerationCancelled by the streaming path.
        """
        with self._active_lock:
            active = self._active.get(request_uid)
            if active is None:
                return False
            event, response = active
            event.set()
        if response is not None:
            # Interrupt real urllib socket reads without closing the response
            # concurrently with its iterator. Lightweight test/custom response
            # objects may not expose a socket; close those as a fallback.
            sock = None
            try:
                raw = getattr(getattr(response, "fp", None), "raw", None)
                sock = getattr(raw, "_sock", None)
                if sock is not None:
                    # Shutdown wakes a pending recv on POSIX. On Windows, closing
                    # the underlying socket as well is needed to reliably release
                    # a thread blocked in HTTPResponse's buffered readline().
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    try:
                        sock.close()
                    except OSError:
                        pass
            except AttributeError:
                sock = None
            if sock is None:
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
            OpenAICompatibleClient._check_cancel(cancel_event)
            return response.read()
        while True:
            OpenAICompatibleClient._check_cancel(cancel_event)
            chunk = reader(65536)
            if not chunk:
                break
            chunks.append(chunk)
        OpenAICompatibleClient._check_cancel(cancel_event)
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
            "temperature", "top_p", "max_tokens", "presence_penalty",
            "frequency_penalty", "stop", "seed",
        }
        if self.native_parameters:
            allowed.update({"top_k", "min_p", "repetition_penalty", "rep_pen", "rep_pen_range",
                "dry_multiplier", "dry_base", "dry_allowed_length", "dry_penalty_last_n", "reasoning_effort"})
        payload.update({key: value for key, value in profile.items()
                        if key in allowed and value is not None})
        request = urllib.request.Request(
            self.base_url + self.chat_path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Accept": "text/event-stream" if stream else "application/json",
                     **self.extra_headers,
                     **({"Authorization": "Bearer " + self.api_key} if self.api_key else {})},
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
                    raise ProviderError("%s response stalled (read timeout: %s seconds)" %
                                         (self.provider_name, self.read_timeout)) from exc
                result = self._content(json.loads(raw.decode("utf-8")))
                diagnostic("generation_completed")
                return result
            accumulated = []
            # Poll-based read loop. On Windows, closing a socket from another
            # thread does not reliably interrupt a thread blocked in
            # BufferedReader.readline(), so use a short socket timeout and
            # re-check the cancel event between reads. The full read_timeout is
            # still enforced as a stall deadline, reset on every received chunk.
            # Lightweight/custom responses may only expose iteration, so fall
            # back to iterating them when readline() is unavailable.
            poll_timeout = 0.5
            readline = getattr(response, "readline", None)
            if readline is not None:
                try:
                    response.fp.raw._sock.settimeout(poll_timeout)
                except (AttributeError, OSError):
                    pass
            stall_deadline = time.monotonic() + max(self.read_timeout, poll_timeout)

            def iter_lines():
                if readline is None:
                    for raw_line in response:
                        yield raw_line
                    return
                while True:
                    self._check_cancel(event)
                    try:
                        raw_line = readline()
                    except socket.timeout:
                        if event.is_set():
                            raise GenerationCancelled("generation cancelled by caller")
                        if time.monotonic() >= stall_deadline:
                            raise ProviderError("%s stream stalled (read timeout: %s seconds)" %
                                                 (self.provider_name, self.read_timeout))
                        continue
                    if not raw_line:
                        return
                    yield raw_line

            try:
                for raw_line in iter_lines():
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
                        raise ProviderError("Invalid SSE JSON chunk: %s" % exc) from exc
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content", "")
                    if isinstance(piece, list):
                        piece = "".join(p.get("text", "") for p in piece if isinstance(p, dict))
                    if piece:
                        accumulated.append(piece)
                        stall_deadline = time.monotonic() + max(self.read_timeout, poll_timeout)
                        if on_update:
                            on_update("".join(accumulated))
            except socket.timeout as exc:
                if event.is_set():
                    raise GenerationCancelled("generation cancelled by caller") from exc
                raise ProviderError("%s stream stalled (read timeout: %s seconds)" %
                                     (self.provider_name, self.read_timeout)) from exc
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
            raise ProviderError("%s HTTP %s: %s" % (self.provider_name, exc.code, detail)) from exc
        except urllib.error.URLError as exc:
            diagnostic("generation_failed", error_type="URLError", cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled while connecting") from exc
            raise ProviderError("Cannot connect to %s at %s: %s" % (self.provider_name, self.base_url, exc)) from exc
        except socket.timeout as exc:
            diagnostic("generation_failed", error_type="TimeoutError", cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled by caller") from exc
            raise ProviderError("%s connection/read timed out" % self.provider_name) from exc
        except (OSError, ValueError) as exc:
            diagnostic("generation_failed", error_type=type(exc).__name__, cancelled=event.is_set())
            if event.is_set():
                raise GenerationCancelled("generation cancelled by caller") from exc
            raise ProviderError("%s response failed: %s" % (self.provider_name, exc)) from exc
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            if request_uid is not None:
                with self._active_lock:
                    self._active.pop(request_uid, None)


class KoboldCPPClient(OpenAICompatibleClient):
    """Legacy-compatible KoboldCPP client with its extended sampling options."""
    def __init__(self, base_url="http://127.0.0.1:5001/v1", timeout=600,
                 connect_timeout=10, read_timeout=180, diagnostics=None):
        super().__init__(base_url, timeout=timeout, connect_timeout=connect_timeout,
            read_timeout=read_timeout, diagnostics=diagnostics, provider_name="koboldcpp",
            native_parameters=True)
        self._version_cache = None
        self._version_cache_at = 0.0
        self._version_lock = threading.Lock()

    def version_info(self, cache_seconds=30):
        """Return a privacy-safe KoboldCpp version/capability snapshot, cached briefly."""
        now = time.monotonic()
        with self._version_lock:
            if self._version_cache is not None and now - self._version_cache_at < cache_seconds:
                return dict(self._version_cache)
            parsed = urlsplit(self.base_url)
            path = parsed.path.rstrip("/")
            if path.endswith("/v1"):
                path = path[:-3]
            url = urlunsplit((parsed.scheme, parsed.netloc, path + "/api/extra/version", "", ""))
            result = {"available": False}
            response = None
            try:
                request = urllib.request.Request(url, headers={"Accept": "application/json"})
                response = urllib.request.urlopen(request, timeout=2)
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("version response must be an object")
                version = payload.get("version")
                if isinstance(version, (str, int, float)):
                    result["version"] = str(version)[:40]
                    result["available"] = True
                capabilities = {}
                for key in ("llm", "vision", "audio", "transcribe", "tts", "embeddings",
                             "txt2img", "music", "websearch", "jinja", "mcp", "router",
                             "protected", "multiplayer", "admin"):
                    if isinstance(payload.get(key), bool):
                        capabilities[key] = payload[key]
                if capabilities:
                    result["capabilities"] = capabilities
                parallel = payload.get("parallelrequests")
                if isinstance(parallel, int) and not isinstance(parallel, bool):
                    result["parallelrequests"] = max(0, min(parallel, 256))
            except Exception as exc:
                result = {"available": False, "error_type": type(exc).__name__}
            finally:
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass
            self._version_cache = result
            self._version_cache_at = now
            return dict(result)
