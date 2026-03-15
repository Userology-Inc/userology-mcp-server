"""
Stdio Bridge for Composio MCP.
Redirects stdin to HTTP POST requests and parses SSE responses to stdout.
Bypasses long-lived SSE connections by using request/response pattern.
Usage: python -m composio_integration.stdio_bridge
"""

import sys
import json
import threading
import requests
import queue
import time
import contextlib
import io
import os

# Ensure we can import local modules when running via python -m or directly
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from composio_integration.config import Config
from composio_integration.tools import init as init_tools
from dotenv import load_dotenv

# Load .env explicitly
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

class StdioBridge:
    def __init__(self):
        self.config = Config.from_env()
        self.session_url: str = ""
        self.input_queue: queue.Queue = queue.Queue()
        self.running = True
        
    def start(self):
        # 1. Initialize Composio Session
        # Redirect stdout to stderr so init logs don't break JSON-RPC stream
        with contextlib.redirect_stdout(sys.stderr):
            try:
                print("Initializing Composio Stdio Bridge (HTTP-RPC)...", file=sys.stderr)
                composio = init_tools(self.config)
                # Use a consistent user ID so session persists if needed?
                # Actually, simpler is new session per run.
                session = composio.create(user_id="userology-bridge-http")
                self.session_url = session.mcp.url
                print(f"Debug: Session URL: {self.session_url}", file=sys.stderr)
            except Exception as e:
                print(f"Error initializing session: {e}", file=sys.stderr)
                sys.exit(1)

        # 2. Start Input Thread
        input_thread = threading.Thread(target=self._input_loop, daemon=True)
        input_thread.start()

        # 3. Main loop: Process input queue and send requests
        self._process_inputs()

    def _input_loop(self):
        """Reads from stdin and puts into queue."""
        try:
            for line in sys.stdin:
                if not self.running:
                    break
                # Only process non-empty lines
                if line.strip():
                    self.input_queue.put(line)
        except Exception:
            pass
        finally:
            self.running = False

    def _process_inputs(self):
        """Sends collected inputs via POST."""
        while self.running:
            try:
                # Get input blocking with timeout to check running state
                try:
                    line = self.input_queue.get(timeout=0.5)
                except queue.Empty:
                    continue

                # Handle the request in a thread so we don't block reading stdin
                # Wait! Standard MCP client might expect ordered responses?
                # JSON-RPC supports out-of-order via ID.
                # So verify threading is safe? Yes.
                threading.Thread(target=self._send_request, args=(line,), daemon=True).start()

            except KeyboardInterrupt:
                self.running = False
                break

    def _send_request(self, data_str):
        """Sends POST request and processes SSE response."""
        try:
            # Parse to ensure valid JSON (optional check)
            # data = json.loads(data_str)
            
            headers = {
                "x-api-key": self.config.composio_api_key,
                "Content-Type": "application/json",
                # The crucial magic header for Composio
                "Accept": "application/json, text/event-stream"
            }
            
            response = requests.post(
                self.session_url,
                headers=headers,
                data=data_str,
                timeout=30 # longer timeout for tool execution
            )
            
            if response.status_code != 200:
                print(f"Error posting request: {response.status_code} - {response.text}", file=sys.stderr)
                return

            # Parse SSE response body
            # Format:
            # event: message
            # data: {...}
            #
            # We look for lines starting with 'data: '
            
            for line in response.iter_lines():
                if line:
                    decoded_line = line.decode('utf-8')
                    if decoded_line.startswith("data: "):
                        json_str = decoded_line[6:]
                        try:
                            # Verify valid JSON
                            msg = json.loads(json_str)
                            # Print to stdout
                            print(json.dumps(msg))
                            sys.stdout.flush()
                        except json.JSONDecodeError:
                            print(f"Error decoding JSON response: {json_str}", file=sys.stderr)
                            
        except Exception as e:
            print(f"Request failed: {e}", file=sys.stderr)

if __name__ == "__main__":
    bridge = StdioBridge()
    bridge.start()
