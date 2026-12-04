"""Local KoboldCPP OpenAI-compatible Chat Completions client."""
import json
import urllib.error
import urllib.request


class KoboldCPPError(RuntimeError):
    pass


class GenerationCancelled(KoboldCPPError):
    """Raised when the caller requests cancellation during streaming generation."""
    pass


class KoboldCPPClient:
    def __init__(self, base_url="http://127.0.0.1:5001/v1", timeout=600):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @staticmethod
    def _content(data):
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise KoboldCPPError("KoboldCPP response has no choices[0].message.content") from exc
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                part.get("text", "") for part in content
                if isinstance(part, dict) and part.get("type") in ("text", "output_text")
            )
        raise KoboldCPPError("Unsupported Chat Completions content type")

    def health(self):
        request = urllib.request.Request(self.base_url + "/models", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 15)) as response:
                data = json.loads(response.read().decode("utf-8"))
            return {"ok": True, "models": data.get("data", [])}
        except Exception as exc:
            return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}

    def chat(self, messages, model, profile=None, stream=False, on_update=None, cancel_event=None):
        profile = dict(profile or {})
        payload = {
            "model": model,
            "messages": messages,
            "stream": bool(stream),
        }
        allowed = {
            "temperature", "top_p", "top_k", "min_p", "max_tokens",
            "presence_penalty", "frequency_penalty", "repetition_penalty",
            "rep_pen", "rep_pen_range", "dry_multiplier", "dry_base",
            "dry_allowed_length", "dry_penalty_last_n", "reasoning_effort",
            "stop", "seed",
        }
        payload.update({key: value for key, value in profile.items() if key in allowed and value is not None})
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "text/event-stream" if stream else "application/json"},
            method="POST",
        )
        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelled("generation cancelled before request was sent")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                if not stream:
                    data = json.loads(response.read().decode("utf-8"))
                    return self._content(data)
                accumulated = []
                for raw_line in response:
                    if cancel_event is not None and cancel_event.is_set():
                        raise GenerationCancelled("generation cancelled by caller")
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
                return "".join(accumulated)
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:2000]
            except Exception:
                detail = str(exc)
            raise KoboldCPPError("KoboldCPP HTTP %s: %s" % (exc.code, detail)) from exc
        except urllib.error.URLError as exc:
            raise KoboldCPPError("Cannot connect to KoboldCPP at %s: %s" % (self.base_url, exc)) from exc
        except TimeoutError as exc:
            raise KoboldCPPError("KoboldCPP request timed out after %s seconds" % self.timeout) from exc
