# PyPI Deployment Guide

This guide walks you through publishing the Userology MCP Server to PyPI so anyone can install it with `pip install userology-mcp-server`.

---

## Prerequisites

### 1. Create a PyPI Account

1. Go to https://pypi.org/account/register/
2. Create an account and verify your email
3. (Recommended) Also register at https://test.pypi.org for testing

### 2. Create an API Token

1. Log in to PyPI
2. Go to Account Settings → API tokens
3. Click "Add API token"
4. Name: `userology-mcp-upload`
5. Scope: "Entire account" (or specific to this project after first upload)
6. **Copy the token** (starts with `pypi-...`) - you won't see it again!

### 3. Install Build Tools

```bash
pip install --upgrade build twine
```

---

## Deployment Steps

### Step 1: Clean Previous Builds

```bash
cd d:\Userology\userology-mcp-server
rm -rf dist/ build/ *.egg-info
```

### Step 2: Build the Package

```bash
python -m build
```

This creates:
- `dist/userology_mcp_server-0.1.0-py3-none-any.whl`
- `dist/userology-mcp-server-0.1.0.tar.gz`

### Step 3: Test on TestPyPI (Optional but Recommended)

Upload to the test repository first:

```bash
twine upload --repository testpypi dist/*
```

When prompted:
- Username: `__token__`
- Password: (paste your TestPyPI API token)

Test installation:
```bash
pip install --index-url https://test.pypi.org/simple/ userology-mcp-server
```

### Step 4: Upload to PyPI

```bash
twine upload dist/*
```

When prompted:
- Username: `__token__`
- Password: (paste your PyPI API token)

---

## Using the Published Package

After publishing, anyone can install it:

```bash
pip install userology-mcp-server
```

Then add to their Claude Desktop config:

```json
{
  "mcpServers": {
    "userology": {
      "command": "userology-mcp",
      "env": {
        "USEROLOGY_TENANT_ID": "their-tenant-id",
        "USEROLOGY_ID_TOKEN": "their-token"
      }
    }
  }
}
```

---

## Version Updates

When releasing a new version:

1. Update version in `pyproject.toml`:
   ```toml
   version = "0.2.0"
   ```

2. Clean, rebuild, and upload:
   ```bash
   rm -rf dist/
   python -m build
   twine upload dist/*
   ```

---

## Security Checklist ✅

Before publishing, verify:

- [x] `.env` is in `.gitignore` (it is!)
- [x] No hardcoded tokens in source code (verified - only config.id_token references)
- [x] `.env.example` contains no real credentials (verified)
- [x] README doesn't expose sensitive data

---

## Troubleshooting

**Error: "File already exists"**
- You can't re-upload the same version. Increment the version number in `pyproject.toml`.

**Authentication failed**
- Make sure username is exactly `__token__` (with double underscores)
- Token must start with `pypi-`

**Import errors after install**
- Check that `packages = ["src/userology_mcp"]` is correct in `pyproject.toml`
