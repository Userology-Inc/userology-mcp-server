"""Quick test script for the Userology MCP server."""
import asyncio
import json
from dotenv import load_dotenv
from userology_mcp.server import create_server_stdio

async def test_tools():
    """Test the MCP server tools directly."""
    load_dotenv()
    
    server, client = create_server_stdio()
    
    print("🚀 Testing Userology MCP Server\n")
    print(f"Server name: {server.name}")
    print(f"Tools registered: {len(server._tool_manager._tools)}\n")
    
    # Test 1: List studies
    print("📋 Test 1: Listing all studies...")
    try:
        result = await client.get("study/all")
        studies = result.get('data', {}).get('studies', [])
        print(f"✓ Found {len(studies)} studies")
        if studies:
            print(f"  First study: {studies[0].get('name')} (ID: {studies[0].get('id')})")
    except Exception as e:
        print(f"✗ Error: {e}")
    
    # Test 2: Check analytics status (if you have studies)
    # Uncomment and replace with your study ID:
    # print("\n📊 Test 2: Getting analytics status...")
    # try:
    #     result = await client.get("analytics/YOUR-STUDY-ID/status")
    #     print(f"✓ Analytics status retrieved")
    #     print(json.dumps(result, indent=2))
    # except Exception as e:
    #     print(f"✗ Error: {e}")
    
    await client.close()
    print("\n✅ Tests complete!")

if __name__ == "__main__":
    asyncio.run(test_tools())
