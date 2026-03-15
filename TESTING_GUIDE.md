# Testing the MCP Server (Without Claude Desktop)

## Method: MCP Inspector Web UI

The MCP Inspector is an official testing tool that opens a web interface where you can:
- See all registered tools and resources
- Execute tools with test parameters
- View responses in real-time

---

## Step-by-Step Instructions

### 1. Set Up Your Credentials

Create a `.env` file in the project directory:

```bash
cd d:\Userology\userology-mcp-server
copy .env.example .env
```

Edit `.env` with your actual credentials:

```env
USEROLOGY_API_BASE_URL=https://dev.userology.info/researcher/api
USEROLOGY_TENANT_ID=your-actual-tenant-id
USEROLOGY_ID_TOKEN=your-actual-firebase-jwt-token
```

**To get your Firebase JWT token:**
1. Open the Userology researcher app in your browser
2. Open DevTools (F12)
3. Go to Application → Local Storage → find `authToken` or similar
4. Copy the JWT token value

---

### 2. Run the MCP Inspector

```bash
npx @modelcontextprotocol/inspector userology-mcp
```

**Expected output:**
```
MCP Inspector running at http://localhost:5173
```

---

### 3. Open the Web UI

1. Open your browser to **http://localhost:5173**
2. You'll see the MCP Inspector interface with:
   - **Left sidebar**: List of all 45 tools
   - **Main panel**: Tool execution interface
   - **Right panel**: Response viewer

---

### 4. Test a Simple Tool

**Example: List all studies**

1. Click **`list_studies`** in the left sidebar
2. The tool has no required parameters
3. Click **"Execute"**
4. View the JSON response in the right panel

**Expected response:**
```json
{
  "studies": [
    {
      "id": "study-abc123",
      "name": "Checkout Flow Redesign",
      "status": "active",
      ...
    }
  ]
}
```

---

### 5. Test a Tool with Parameters

**Example: Get a specific study**

1. Click **`get_study`** in the left sidebar
2. You'll see a form with required parameter: `study_id`
3. Enter a study ID (e.g., `study-abc123`)
4. Click **"Execute"**
5. View the detailed study data

---

### 6. Test the Full Workflow

Try this sequence to verify everything works:

**A. Create a study**
- Tool: `create_study`
- Parameters:
  - `study_name`: "Test Study from MCP"
  - `study_description`: "Testing the MCP server"
- Copy the returned `study_id` from the response

**B. Add a section**
- Tool: `create_section`
- Parameters:
  - `study_id`: (paste the ID from step A)
  - `section_type`: "prototype"
  - `name`: "Prototype Test Section"
- Copy the returned `section_id`

**C. Get interview guides**
- Tool: `get_interview_guides`
- Parameters:
  - `study_id`: (same ID from step A)
- Should return empty array (no guides generated yet)

**D. Generate a guide**
- Tool: `generate_guide`
- Parameters:
  - `study_id`: (ID from step A)
  - `section_id`: (ID from step B)
- Wait 30-60 seconds for AI generation

**E. Verify the guide was created**
- Tool: `get_interview_guides`
- Parameters:
  - `study_id`: (ID from step A)
- Should now return the generated guide content

---

## Alternative: Command-Line Testing

If you prefer the terminal, you can test individual tools directly:

```bash
# Set environment variables
$env:USEROLOGY_TENANT_ID="your-tenant-id"
$env:USEROLOGY_ID_TOKEN="your-token"

# Test the server starts
python -m userology_mcp.server
```

Then send MCP protocol messages via stdin (advanced usage).

---

## Troubleshooting

### Inspector doesn't start
```bash
# Install Node.js if not already installed
# Then run:
npx @modelcontextprotocol/inspector --help
```

### Authentication errors
- Verify `.env` file is in `d:\Userology\userology-mcp-server\`
- Verify `USEROLOGY_TENANT_ID` matches your organization
- Verify `USEROLOGY_ID_TOKEN` is a valid Firebase JWT (not expired)

### Tool execution fails
- Check the error message in the Inspector's response panel
- Common issues:
  - Invalid study ID → use `list_studies` to get valid IDs
  - Missing required parameters → check the tool schema
  - API timeout → expected for generation tools (30-120s)

---

## Next Steps After Testing

Once you've verified the tools work via Inspector:

1. **Use with Claude Desktop** — Add to config (see README.md)
2. **Use with Cursor** — Add to MCP settings
3. **Use with custom agents** — Import as a Python module
4. **Deploy as SSE server** — Use `server.run(transport="sse")` for remote access
