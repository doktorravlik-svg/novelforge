"""Socket-level tests for OpenAI-compatible SSE streaming and cancellation.

These tests use a local HTTP server. They exercise the real urllib/socket transport,
but do not claim to test a live KoboldCPP or hosted provider.
"""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from novelforge_runtime.koboldcpp_client import (
    GenerationCancelled,
    OpenAICompatibleClient,
)


class ProviderStreamingTests(unittest.TestCase):
    def _server(self, block_after_first=False):
        first_chunk_sent = threading.Event()
        release_stream = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(
                    b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
                )
                self.wfile.flush()
                first_chunk_sent.set()
                if block_after_first:
                    release_stream.wait(3)
                else:
                    self.wfile.write(
                        b'data: {"choices":[{"delta":{"content":" world"}}]}\n\n'
                    )
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread, first_chunk_sent, release_stream

    def test_sse_stream_assembles_content_and_reports_progress(self):
        server, thread, sent, release = self._server()
        try:
            client = OpenAICompatibleClient(
                "http://127.0.0.1:%d/v1" % server.server_port,
                connect_timeout=2, read_timeout=2,
            )
            progress = []
            result = client.chat(
                [{"role": "user", "content": "write"}], "test-model",
                stream=True, on_update=progress.append, request_uid="sse-success",
            )
            self.assertTrue(sent.is_set())
            self.assertEqual(result, "Hello world")
            self.assertEqual(progress, ["Hello", "Hello world"])
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_cancel_closes_a_blocked_sse_socket_read(self):
        server, thread, sent, release = self._server(block_after_first=True)
        try:
            client = OpenAICompatibleClient(
                "http://127.0.0.1:%d/v1" % server.server_port,
                connect_timeout=2, read_timeout=5,
            )
            progress = []
            errors = []

            def run():
                try:
                    client.chat(
                        [{"role": "user", "content": "write"}], "test-model",
                        stream=True, on_update=progress.append,
                        request_uid="sse-cancel",
                    )
                except Exception as exc:
                    errors.append(exc)

            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(sent.wait(2))
            self.assertTrue(self._wait_for_progress(client, progress))
            self.assertTrue(client.cancel("sse-cancel"))
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive(), "cancel did not interrupt blocked SSE read")
            self.assertEqual(progress, ["Hello"])
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], GenerationCancelled)
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    @staticmethod
    def _wait_for_progress(client, progress):
        # on_update is invoked after the response has been registered as active.
        deadline = threading.Event()
        for _ in range(200):
            if progress:
                return True
            deadline.wait(0.005)
        return False

    def test_cancel_interrupts_blocked_non_stream_read(self):
        first_chunk_sent = threading.Event()
        release_stream = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                # Send a partial JSON body, then block without closing.
                self.wfile.write(b'{"choices":[{"message":{"cont')
                self.wfile.flush()
                first_chunk_sent.set()
                release_stream.wait(3)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = OpenAICompatibleClient(
                "http://127.0.0.1:%d/v1" % server.server_port,
                connect_timeout=2, read_timeout=5,
            )
            errors = []

            def run():
                try:
                    client.chat(
                        [{"role": "user", "content": "write"}], "test-model",
                        stream=False, request_uid="ns-cancel",
                    )
                except Exception as exc:
                    errors.append(exc)

            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(first_chunk_sent.wait(2))
            time.sleep(0.2)  # let the reader enter the poll loop
            self.assertTrue(client.cancel("ns-cancel"))
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive(), "cancel did not interrupt blocked non-stream read")
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], GenerationCancelled)
        finally:
            release_stream.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
