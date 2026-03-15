"""
Simple MCP Proxy for Claude Desktop.

Usage:
    python -m composio_integration.mcp_proxy
"""

import http.server
import socketserver
import requests
import sys
import os

from .config import Config
from .tools import init as init_tools

PORT = 9000
    
class ProxyHandler(http.server.BaseHTTPRequestHandler):
    target_url: str = ""
    api_key: str = ""

    def do_GET(self):
        start_msg = f"Proxying {self.path} to {self.target_url}"
        print(start_msg)
        
        try:
            # Forward the request to Composio with headers
            headers = {"x-api-key": self.api_key}
            if "Accept" in self.headers:
                headers["Accept"] = self.headers["Accept"]
            
            print(f"DEBUG: Connecting with headers: {headers}")
                
            with requests.get(
                self.target_url,
                headers=headers,
                stream=True,
                timeout=None
            ) as r:
                # Forward status code
                self.send_response(r.status_code)
                
                # Forward relevant headers
                for key, value in r.headers.items():
                    if key.lower() in ("content-type", "cache-control", "connection"):
                        self.send_header(key, value)
                self.end_headers()

                # Stream content
                for chunk in r.iter_content(chunk_size=None):
                    if chunk:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        
        except Exception as e:
            print(f"Error proxying request: {e}", file=sys.stderr)
            try:
                self.send_error(500, str(e))
            except:
                pass


if __name__ == "__main__":
    # Allow address reuse
    socketserver.TCPServer.allow_reuse_address = True
    
    print("Initializing Composio Session...")
    try:
        config = Config.from_env()
        composio = init_tools(config)
        session = composio.create(user_id="userology-proxy-user")
        
        ProxyHandler.target_url = session.mcp.url
        ProxyHandler.api_key = config.composio_api_key
        
        print(f"✅ Session Type: {session.mcp.type}")
        print(f"✅ Session URL: {ProxyHandler.target_url}")
    except Exception as e:
        print(f"❌ Failed to init Composio: {e}")
        sys.exit(1)
    
    print(f"🚀 Starting Local Proxy on port {PORT}...")
    print(f"TARGET: {ProxyHandler.target_url}")
    print(f"\nConfigure Claude Desktop with:\n")
    print(f'  "url": "http://localhost:{PORT}/sse"')
    print(f"\nPress Ctrl+C to stop.")
    
    with socketserver.TCPServer(("", PORT), ProxyHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping proxy...")
            httpd.server_close()
