 # mcp-client-py

 Python port of the TypeScript MCP client. Provides:

 - CLI chat loop that connects to an MCP server and uses OpenAI tool-calling
 - FastAPI server with `/health` and `/chat` endpoints, runnable via uvicorn

 [Demo walkthrough](https://www.loom.com/share/2aff2b687c2a4e39b3b1b8af3b3ed3c4)

 ## Requirements

 - Python 3.10+
 - Environment variables:
   - `OPENAI_API_KEY`
   - `MCP_SERVER_API_TOKEN`
   - `MCP_SERVER_URL`

 Optionally create a `.env` file with the above keys.

 ## Install

 ```bash
uv sync
 ```

## Run CLI

**Recommended (VS Code / Cursor launch config):**

- Open this workspace in VS Code or Cursor.
- Make sure you have a `.env` file with the required variables.
- Open the Run/Debug panel and choose one of:
  - `Python: MCP Client (CLI)`
  - `Python: MCP Client (CLI) Local`
  - `Python: MCP Client (CLI) Remote`
- Start debugging.

Once running:

- Type queries; `quit` to exit.

## Run Server (uvicorn)

**Recommended (VS Code / Cursor launch config):**

- Open this workspace in VS Code or Cursor.
- Make sure you have a `.env` file with the required variables.
- Open the Run/Debug panel and choose `Python: MCP Client Server (uvicorn)`.
- Start debugging.
