 # mcp-client-py

 Python port of the TypeScript MCP client. Provides:

 - CLI chat loop that connects to an MCP server and uses OpenAI tool-calling
 - FastAPI server with `/health` and `/chat` endpoints, runnable via uvicorn

 ## Requirements

 - Python 3.10+
 - Environment variables:
   - `OPENAI_API_KEY`
   - `MCP_SERVER_API_TOKEN`
   - `MCP_SERVER_URL`

 Optionally create a `.env` file with the above keys.

 ## Install

 ```bash
 pip install -e .
 ```

 ## Run CLI

 ```bash
 mcp-client-cli
 ```

 - Type queries; `quit` to exit
 - Use `./<prompt_name>` to add a prompt to context

 ## Run Server (uvicorn)

 ```bash
 mcp-client-server
 # or
 uvicorn mcp_client_py.server:app --host 0.0.0.0 --port 8000
 ```

 ### Endpoints

 - `GET /health` → `{ "status": "ok" }`
 - `POST /chat` with body `{ "query": "..." }`


