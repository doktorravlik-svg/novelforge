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
    # Short socket timeout used by the poll-based read loops. A blocked read
    # wakes at least this often so a cancel event is noticed promptly even on
    # Windows, where closing a socket from another thread does not interrupt a
    # thread already blocked in a buffered read.
    POLL_TIMEOUT = 0.5
    # Upper bound on a single response body to avoid unbounded memory use
    # (CWE-400) if a misconfigured endpoint streams a huge payload.
    MAX_RESPONSE_BYTES = 64 * 1024 * 1024

    def __init__(self, base_url, timeout=600, connect_timeout=10, read_timeout=180,
                 diagnostics=None, provider_name="openai_compatible", api_key=None,
                 extra_headers=None, native_parameters=False, chat_path="/chat/completions",
                 models_path="/models", direct_mode=False):
        if not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
            raise ValueError("provider base_url must be an HTTP(S) URL")
        self.base_url = base_url.rstrip("/")
        self.provider_name = str(provider_name)
        self.api_key = api_key
        self.extra_headers = dict(extra_headers or {})
        self.native_parameters = bool(native_parameters)
        self.direct_mode = bool(direct_mode)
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
                data = json.loads(self._read_capped(response).decode("utf-8"))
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
        """Signal cancellation to the thread that owns the active request.

        Real urllib responses are read through a poll loop (short socket
        timeout + cancel check), so the reader thread notices the event and
        closes the response itself within one poll interval. Forcibly shutting
        down or closing the socket from this thread is unsafe for TLS
        (ssl.SSLSocket is not thread-safe and shutdown() may block or raise
        SSLError while another thread is inside recv) and unnecessary once the
        poll loop is running. Lightweight test/custom responses that expose no
        pollable socket are closed as a fallback so a blocked iterator is
        released.
        """
        with self._active_lock:
            active = self._active.get(request_uid)
            if active is None:
                return False
            event, response = active
            event.set()
        if response is not None:
            sock = None
            try:
                sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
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

    def _read_response(self, response, cancel_event, total_deadline):
        reader = getattr(response, "read1", None)
        if reader is None:
            # Lightweight/custom response without read1(): read it whole.
            self._check_cancel(cancel_event)
            return self._cap_bytes(response.read())
        # Poll-based read so cancel() is noticed on Windows too (a blocked
        # read1() is not interrupted by closing the socket from another thread).
        poll_timeout = min(self.POLL_TIMEOUT, self.read_timeout, self.timeout)
        try:
            sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
            if sock is not None:
                sock.settimeout(poll_timeout)
        except (AttributeError, OSError):
            pass
        chunks = []
        total = 0
        stall_deadline = min(time.monotonic() + max(self.read_timeout, poll_timeout), total_deadline)
        while True:
            self._check_cancel(cancel_event)
            try:
                chunk = reader(65536)
            except socket.timeout:
                if cancel_event.is_set():
                    raise GenerationCancelled("generation cancelled by caller")
                now = time.monotonic()
                if now >= total_deadline:
                    raise ProviderError("%s response exceeded total timeout (%s seconds)" %
                                         (self.provider_name, self.timeout))
                if now >= stall_deadline:
                    raise ProviderError("%s response stalled (read timeout: %s seconds)" %
                                         (self.provider_name, self.read_timeout))
                continue
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > self.MAX_RESPONSE_BYTES:
                raise ProviderError("%s response exceeded %d bytes" %
                                     (self.provider_name, self.MAX_RESPONSE_BYTES))
            stall_deadline = min(time.monotonic() + max(self.read_timeout, poll_timeout), total_deadline)
        self._check_cancel(cancel_event)
        return b"".join(chunks)

    def _cap_bytes(self, data):
        if len(data) > self.MAX_RESPONSE_BYTES:
            raise ProviderError("%s response exceeded %d bytes" %
                                 (self.provider_name, self.MAX_RESPONSE_BYTES))
        return data

    def _read_capped(self, response):
        # Read at most MAX_RESPONSE_BYTES+1 so an oversized body is rejected
        # before it is fully buffered. Fall back for readers without a size arg.
        try:
            data = response.read(self.MAX_RESPONSE_BYTES + 1)
        except TypeError:
            data = response.read()
        return self._cap_bytes(data)

    def chat(self, messages, model, profile=None, stream=False, on_update=None,
             cancel_event=None, request_uid=None):
        # Phase 6 slice 9: last provider-reported usage for token-usage
        # telemetry (see token_usage.py). Reset per call so a provider that
        # reports nothing never inherits stale counters.
        self.last_usage = None
        self.last_finish_reason = None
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
        if self.native_parameters or self.direct_mode:
            allowed.update({"top_k", "min_p", "repetition_penalty", "rep_pen", "rep_pen_range",
                "dry_multiplier", "dry_base", "dry_allowed_length", "dry_penalty_last_n", "reasoning_effort",
                "xtc_threshold", "xtc_probability", "dynatemp_range", "dynatemp_exponent", "ignore_eos",
                "top_nsigma", "adaptive_target", "thinking_budget", "cache_prompt", "chat_template_kwargs"})
        payload.update({key: value for key, value in profile.items()
                        if key in allowed and value is not None})
        # KoboldCpp-only: tag the request so POST /api/extra/abort can stop
        # exactly this generation (multiuser-safe) instead of the current one.
        if self.native_parameters and request_uid:
            payload["genkey"] = request_uid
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
        total_deadline = started_at + self.timeout
        try:
            self._check_cancel(event)
            response = urllib.request.urlopen(request, timeout=min(self.timeout, self.connect_timeout))
            if request_uid is not None:
                with self._active_lock:
                    if event.is_set():
                        response.close()
                        raise GenerationCancelled("generation cancelled while connecting")
                    self._active[request_uid] = (event, response)
            if not stream:
                try:
                    raw = self._read_response(response, event, total_deadline)
                except socket.timeout as exc:
                    raise ProviderError("%s response stalled (read timeout: %s seconds)" %
                                         (self.provider_name, self.read_timeout)) from exc
                data = json.loads(raw.decode("utf-8"))
                result = self._content(data)
                if isinstance(data, dict):
                    self.last_usage = data.get("usage")
                    choices = data.get("choices") or []
                    if choices:
                        self.last_finish_reason = choices[0].get("finish_reason")
                diagnostic("generation_completed")
                return result
            accumulated = []
            finish = None
            # Poll-based read loop. On Windows, closing a socket from another
            # thread does not reliably interrupt a thread blocked in
            # BufferedReader.readline(), so use a short socket timeout and
            # re-check the cancel event between reads. The full read_timeout is
            # enforced as a stall deadline, reset on every received line (so SSE
            # comments/keep-alives count as activity), and the overall duration
            # is bounded by total_deadline (self.timeout). Lightweight/custom
            # responses may only expose iteration, so fall back to iterating
            # them when readline() is unavailable.
            poll_timeout = min(self.POLL_TIMEOUT, self.read_timeout, self.timeout)
            readline = getattr(response, "readline", None)
            if readline is not None:
                try:
                    response.fp.raw._sock.settimeout(poll_timeout)
                except (AttributeError, OSError):
                    pass

            def next_stall_deadline():
                return min(time.monotonic() + max(self.read_timeout, poll_timeout), total_deadline)

            stall_deadline = next_stall_deadline()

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
                        now = time.monotonic()
                        if now >= total_deadline:
                            raise ProviderError("%s stream exceeded total timeout (%s seconds)" %
                                                 (self.provider_name, self.timeout))
                        if now >= stall_deadline:
                            raise ProviderError("%s stream stalled (read timeout: %s seconds)" %
                                                 (self.provider_name, self.read_timeout))
                        continue
                    if not raw_line:
                        return
                    yield raw_line

            try:
                for raw_line in iter_lines():
                    self._check_cancel(event)
                    # Any received line proves the connection is alive; reset the
                    # stall deadline (covers SSE comments, keep-alives, blanks).
                    stall_deadline = next_stall_deadline()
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
                    if isinstance(chunk, dict) and isinstance(chunk.get("usage"), dict):
                        self.last_usage = chunk["usage"]
                    if isinstance(chunk, dict) and "error" in chunk and not chunk.get("choices"):
                        detail = chunk.get("error")
                        if isinstance(detail, dict):
                            detail = detail.get("message", detail)
                        raise ProviderError("%s stream error: %s" % (self.provider_name, detail))
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    delta = choice.get("delta") or {}
                    piece = delta.get("content", "")
                    if isinstance(piece, list):
                        piece = "".join(p.get("text", "") for p in piece
                                        if isinstance(p, dict) and p.get("type") in ("text", "output_text"))
                    if piece:
                        accumulated.append(piece)
                        if on_update:
                            on_update("".join(accumulated))
                    finish = choice.get("finish_reason")
                    if finish in ("content_filter", "error"):
                        raise ProviderError("%s generation stopped: finish_reason=%s" %
                                             (self.provider_name, finish))
            except socket.timeout as exc:
                if event.is_set():
                    raise GenerationCancelled("generation cancelled by caller") from exc
                raise ProviderError("%s stream stalled (read timeout: %s seconds)" %
                                     (self.provider_name, self.read_timeout)) from exc
            self._check_cancel(event)
            self.last_finish_reason = finish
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
        self._version_cache_expiry = 0.0
        self._version_lock = threading.Lock()

    def _extra_base(self):
        parsed = urlsplit(self.base_url)
        path = parsed.path.rstrip("/")
        if path.lower().endswith("/v1"):
            path = path[:-3]
        return parsed.scheme, parsed.netloc, path

    def cancel(self, request_uid):
        cancelled = super().cancel(request_uid)
        # Best-effort server-side abort so KoboldCpp stops GPU work at once
        # (notably during long prompt ingestion before the first token). The
        # genkey targets only this request, so it is safe under --multiuser.
        try:
            scheme, netloc, path = self._extra_base()
            url = urlunsplit((scheme, netloc, path + "/api/extra/abort", "", ""))
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = "Bearer " + self.api_key
            req = urllib.request.Request(
                url, data=json.dumps({"genkey": request_uid}).encode("utf-8"),
                headers=headers, method="POST")
            try:
                urllib.request.urlopen(req, timeout=0.5).close()
            except Exception:
                pass
        except Exception:
            pass
        return cancelled

    def version_info(self, cache_seconds=30):
        """Return a privacy-safe KoboldCpp version/capability snapshot, cached briefly.

        Successful lookups are cached for ``cache_seconds``. A transient network
        failure is cached only briefly (at most a couple of seconds) so a server
        that is still starting up is not reported as unavailable for the full TTL
        (avoids cache poisoning).
        """
        now = time.monotonic()
        with self._version_lock:
            if self._version_cache is not None and now < self._version_cache_expiry:
                return dict(self._version_cache)
            scheme, netloc, path = self._extra_base()
            url = urlunsplit((scheme, netloc, path + "/api/extra/version", "", ""))
            result = {"available": False}
            available = False
            response = None
            try:
                request = urllib.request.Request(url, headers={"Accept": "application/json"})
                response = urllib.request.urlopen(request, timeout=2)
                payload = json.loads(self._read_capped(response).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("version response must be an object")
                version = payload.get("version")
                if isinstance(version, (str, int, float)):
                    result["version"] = str(version)[:40]
                    result["available"] = True
                    available = True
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
                # Real allocated context size (Password: No). Best-effort: a
                # failure here must not fail the whole version snapshot.
                try:
                    ctx_url = urlunsplit((scheme, netloc, path + "/api/extra/true_max_context_length", "", ""))
                    ctx_resp = urllib.request.urlopen(
                        urllib.request.Request(ctx_url, headers={"Accept": "application/json"}), timeout=2)
                    try:
                        ctx_payload = json.loads(self._read_capped(ctx_resp).decode("utf-8"))
                    finally:
                        ctx_resp.close()
                    if isinstance(ctx_payload, dict) and isinstance(ctx_payload.get("value"), int):
                        result["max_context_length"] = ctx_payload["value"]
                except Exception:
                    pass
            except Exception as exc:
                result = {"available": False, "error_type": type(exc).__name__}
            finally:
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass
            ttl = cache_seconds if available else min(cache_seconds, 2.0)
            self._version_cache = result
            self._version_cache_at = now
            self._version_cache_expiry = now + ttl
            return dict(result)
