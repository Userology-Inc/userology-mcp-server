# Alternative Testing Methods (No npm Inspector needed)

## Option 1: Direct Python Test Script

Create a simple test script that calls tools directly without needing the Inspector:

```python
# test_mcp.py
import asyncio
import os
from dotenv import load_dotenv
from userology_mcp.server import create_server

async def test_tools():
    """Test the MCP server tools directly."""
    load_dotenv()
    
    server, client = create_server()
    
    print("🚀 Testing Userology MCP Server\n")
    print(f"Server name: {server.name}")
    print(f"Tools registered: {len(server._tool_manager._tools)}\n")
    
    # Test 1: List studies
    print("📋 Test 1: Listing all studies...")
    try:
        result = await client.get("study/all")
        print(f"✓ Found {len(result.get('data', {}).get('studies', []))} studies")
    except Exception as e:
        print(f"✗ Error: {e}")
    
    # Test 2: Get study details (if you have a study ID)
    # study_id = "your-study-id-here"
    # print(f"\n📖 Test 2: Getting study {study_id}...")
    # try:
    #     result = await client.get(f"study/{study_id}")
    #     print(f"✓ Study name: {result.get('data', {}).get('name')}")
    # except Exception as e:
    #     print(f"✗ Error: {e}")
    
    await client.close()
    print("\n✅ Tests complete!")

if __name__ == "__main__":
    asyncio.run(test_tools())
```

**Run it:**
```bash
python test_mcp.py
```

---

## Option 2: Interactive Python REPL

Test tools interactively in the Python shell:

```bash
python
```

```python
import asyncio
import os
os.environ['USEROLOGY_TENANT_ID'] = 'your-tenant-id'
os.environ['USEROLOGY_ID_TOKEN'] = 'your-token'

from userology_mcp.server import create_server

# Create server
server, client = await create_server()

# Test list_studies
result = await client.get("study/all")
print(result)

# Test create_study
result = await client.post("study/setup/draft", body={
    "studyName": "MCP Test Study",
    "tenantId": client.config.tenant_id
})
print(result)

# Close when done
await client.close()
```

---

## Option 3: Use with Claude Desktop (Skip Inspector)

You can skip the Inspector entirely and go straight to Claude Desktop:

1. **Find Claude Desktop config:**
   ```
   %APPDATA%\Claude\claude_desktop_config.json
   ```

2. **Edit the config:**
   ```json
   {
     "mcpServers": {
       "userology": {
         "command": "python",
         "args": ["-m", "userology_mcp.server"],
         "env": {
           "USEROLOGY_TENANT_ID": "your-tenant-id",
           "USEROLOGY_ID_TOKEN": "your-firebase-jwt"
         }
       }
     }
   }
   ```

3. **Restart Claude Desktop**

4. **Test by asking Claude:**
   - "List my Userology studies"
   - "Create a new study called Test"

---

## Option 4: Fix Disk Space & Retry Inspector

If you want to use the Inspector after freeing space:

```bash
# Clear npm cache
npm cache clean --force

# Check disk space
Get-PSDrive C

# Retry Inspector
npx @modelcontextprotocol/inspector userology-mcp
```
