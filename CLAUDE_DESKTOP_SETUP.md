# Claude Desktop Setup Instructions

## 📋 Copy-Paste Ready Configuration

I've created `claude_desktop_config.json` with your credentials already filled in!

---

## Steps to Set Up

### 1. **Find Claude Desktop Config File**

Open this location in Explorer:
```
%APPDATA%\Claude
```

Or paste this in File Explorer address bar:
```
C:\Users\Anurag\AppData\Roaming\Claude
```

### 2. **Edit or Create the Config File**

- If `claude_desktop_config.json` **exists**: Open it and merge the content
- If it **doesn't exist**: Create a new file named `claude_desktop_config.json`

### 3. **Paste the Configuration**

Copy the entire contents from:
```
d:\Userology\userology-mcp-server\claude_desktop_config.json
```

And paste into:
```
%APPDATA%\Claude\claude_desktop_config.json
```

**Or use this command to copy automatically:**
```powershell
Copy-Item "d:\Userology\userology-mcp-server\claude_desktop_config.json" "$env:APPDATA\Claude\claude_desktop_config.json"
```

### 4. **Restart Claude Desktop**

- Completely quit Claude Desktop (close all windows)
- Reopen Claude Desktop
- Wait 5-10 seconds for MCP servers to initialize

### 5. **Test It!**

In Claude Desktop, try these commands:

```
List my Userology studies
```

```
Create a new study called "Claude MCP Test Study" 
for testing our new checkout flow
```

```
What analytics are available for study [study-id]?
```

---

## ✅ Success Indicators

You'll know it's working when:
- Claude can list your Userology studies
- Claude can create new studies
- Claude can fetch analytics and reports
- You'll see tool call indicators in Claude's responses (🔧 icons)

---

## 🔧 Troubleshooting

**Claude says "I don't have access to Userology tools":**
- Restart Claude Desktop completely
- Check the config file is in the correct location
- Verify the JSON syntax is valid (no trailing commas)

**Authentication errors:**
- Your JWT token may have expired (they expire after ~1 hour)
- Get a fresh token from the Userology app (DevTools → Application → Local Storage)
- Update the `USEROLOGY_ID_TOKEN` in the config

**Python not found:**
- Verify Python is in your PATH: `python --version`
- Or use the full path: `"command": "C:\\Users\\Anurag\\AppData\\Local\\Programs\\Python\\Python312\\python.exe"`
