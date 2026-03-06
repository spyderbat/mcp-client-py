from __future__ import annotations

import asyncio
from email import message
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from mcp.types import (
    ListResourcesResult,
    ReadResourceResult,
    Resource,
    TextResourceContents,
    BlobResourceContents,
)
from openai import OpenAI
from mcp.client.session_group import ClientSessionGroup, StreamableHttpParameters

load_dotenv()

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
MCP_SERVER_API_KEY = os.environ.get("MCP_SERVER_API_TOKEN")
MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL")
MCP_LOG_LEVEL = os.environ.get("MCP_LOG_LEVEL", "DEBUG").upper()


if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set")
if not MCP_SERVER_URL:
    raise RuntimeError("MCP_SERVER_URL is not set")


@dataclass
class MCPClient:
    name: str = "mcp-client-cli"
    version: str = "1.0.0"

    # runtime fields
    openai: OpenAI = field(init=False)
    session_group: Optional[ClientSessionGroup] = field(default=None, init=False)
    session: Optional[Any] = field(default=None, init=False)

    tools: List[Dict[str, Any]] = field(default_factory=list, init=False)
    resources: List[Dict[str, Any]] = field(default_factory=list, init=False)
    prompts: List[Dict[str, Any]] = field(default_factory=list, init=False)

    resource_messages: List[Dict[str, str]] = field(default_factory=list, init=False)
    prompt_messages: List[Dict[str, str]] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self.openai = OpenAI(api_key=OPENAI_API_KEY)

    async def _preload_resources(self) -> None:
        if not self.session:
            return
        try:
            resources_result: ListResourcesResult = await self.session.list_resources()  # type: ignore[assignment]
            resources: List[Resource] = resources_result.resources or []
            self.resources = resources  # keep cached list
            print("Available resources:", [r.name or r.uri for r in resources])

            for res in resources:
                try:
                    read: ReadResourceResult = await self.session.read_resource(uri=res.uri)  # type: ignore[assignment]
                    contents = read.contents or []

                    text_parts: List[str] = []
                    for item in contents:
                        if isinstance(item, TextResourceContents):
                            # Treat unset mimeType as text/plain; include only plain text
                            if item.mimeType in (None, "text/plain") and item.text:
                                text_parts.append(item.text)
                        elif isinstance(item, BlobResourceContents):
                            # Skip blobs for textual context
                            continue
                        else:
                            # Unknown content type: fall back to JSON string
                            try:
                                text_parts.append(json.dumps(item.model_dump()))  # type: ignore[attr-defined]
                            except Exception:
                                text_parts.append(str(item))

                    content_str = "\n".join(text_parts) if text_parts else ""
                    name = res.name or res.uri
                    print(f"Fetched resource: {name} ({len(content_str)} bytes)")
                    self.resource_messages.append({
                        "role": "system",
                        "content": f"Resource {name} ({res.description}):\n{content_str}",
                    })
                except Exception as e:  # noqa: PERF203
                    print("Failed to read resource", res.uri, e)
        except Exception as e:
            print("Failed to list resources:", e)

    async def _preload_prompts(self) -> None:
        if not self.session:
            return
        try:
            prompts_result = await self.session.list_prompts()
            self.prompts = (prompts_result.prompts or []) 
            print("Available prompts:", [p.name for p in self.prompts])

            for p in self.prompts:
                try:
                    got = await self.session.get_prompt(name=p.name, arguments={})  # type: ignore[index]
                    messages = getattr(got, "messages", None) or getattr(got, "prompt", None) or got
                    
                    
                    content_str = json.loads(messages[0].content.text).get("messages")[0].get("content").get("text")
                    desc_str = json.loads(messages[0].content.text).get("messages")[0].get("description")
                    self.prompt_messages.append({
                        "name": p.name,
                        "description": desc_str,
                        "role": "system",
                        "content": f"Prompt {p.name}:\n{content_str}",
                    })
                except Exception as e:  # noqa: PERF203
                    print("Failed to get prompt", p.get("name"), e)
        except Exception as e:
            print("Failed to list prompts:", e)

    async def _add_prompt_to_context_by_name(self, name: str) -> None:
        prompt = next((p for p in self.prompts if p.name == name), None)
        if not prompt:
            raise RuntimeError(f"Prompt not found: {name}")
        got = await self.session.get_prompt(name=name, arguments={})
        messages = getattr(got, "messages", None) or getattr(got, "prompt", None) or got
        message = messages[0] if messages else None
        #payload = {"description": message.description, "message": message.messages}
        content_str = message.content.text if message else ""
        self.prompt_messages.append({"role": "system", "content": f"Prompt {name}:\n{content_str}"})


    async def _call_mcp_tool_and_format(self, tool_name: str, tool_args: Dict[str, Any]) -> str:
        if not self.session:
            raise RuntimeError("Not connected")
        result = await self.session.call_tool(name=tool_name, arguments=tool_args)
        result_content: Any = getattr(result, "content", None)
        
        # Handle TextContent objects and content lists
        if result_content is None:
            return json.dumps(result.__dict__ if hasattr(result, "__dict__") else {})
        
        # If it's a list of content items (e.g., TextContent objects)
        if isinstance(result_content, list):
            text_parts = []
            for item in result_content:
                # Check if it's a TextContent object with a 'text' attribute
                if hasattr(item, "text"):
                    text_parts.append(item.text)
                elif isinstance(item, str):
                    text_parts.append(item)
                else:
                    text_parts.append(json.dumps(item if hasattr(item, "__dict__") else item))
            return "\n".join(text_parts) if text_parts else ""
        
        # If it's a single TextContent object
        if hasattr(result_content, "text"):
            return result_content.text
        
        # If it's already a string
        if isinstance(result_content, str):
            return result_content
        
        # Otherwise, JSON encode it
        return json.dumps(result_content if result_content is not None else {})


    async def connect_to_server(self) -> None:
        if not MCP_SERVER_API_KEY:
            raise RuntimeError("MCP_SERVER_API_TOKEN is not set")

        print(f"Connecting to MCP server: {MCP_SERVER_URL}")
        self.session_group = ClientSessionGroup()
        server_params = StreamableHttpParameters(
            url=MCP_SERVER_URL,
            headers={"Authorization": f"Bearer {MCP_SERVER_API_KEY}"},
        )
        self.session = await self.session_group.connect_to_server(server_params)

        tools_result = await self.session.list_tools()
        tools: List[Dict[str, Any]] = []
        for t in getattr(tools_result, "tools", []) or []:
            tools.append(
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.inputSchema
                }
            )
        self.tools = tools
        print("Connected to server with tools:", [t.get("name") for t in self.tools])

#        await self._preload_resources()
        await self._preload_prompts()

    async def process_query(self, query: str) -> str:
        first_prompt = self.prompt_messages[0] if self.prompt_messages else None
        messages: List[Dict[str, Any]] = []
        if first_prompt:
            messages.append(first_prompt)
        messages.extend(self.resource_messages)
        messages.append({"role": "user", "content": query})

        try:
            final_text: List[str] = []
            iterations = 0
            # Track recent tool calls to detect infinite loops
            recent_tool_calls: List[tuple[str, str]] = []
            while iterations < 10:
                iterations += 1
                response = self.openai.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=messages,  # type: ignore[arg-type]
                    max_tokens=200,
                    tool_choice="auto",
                    tools=[
                        {
                            "type": "function",
                            "function": {
                                "name": t["name"],
                                "description": t.get("description"),
                                "parameters": t.get("input_schema"),
                            },
                        }
                        for t in self.tools
                    ],
                )

                for choice in response.choices:
                    text = (choice.message.content or "") if choice.message else ""
                    if text:
                        final_text.append(text)

                first = response.choices[0]
                tool_calls = getattr(first.message, "tool_calls", None) if first.message else None
                finish_reason = getattr(first, "finish_reason", None)
                print("finish_reason:", finish_reason)
                
                # If there are tool calls, process them and continue the loop
                if tool_calls and len(tool_calls) > 0:
                    # Format assistant message properly for OpenAI API
                    assistant_msg = {
                        "role": "assistant",
                        "content": first.message.content or None,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {
                                    "name": call.function.name if call.function else "",
                                    "arguments": call.function.arguments if call.function else "{}",
                                },
                            }
                            for call in tool_calls
                        ],
                    }
                    messages.append(assistant_msg)  # type: ignore[arg-type]

                    # Execute each tool call
                    for call in tool_calls:
                        tool_name = call.function.name if call.function else None
                        tool_args_raw = call.function.arguments if call.function else "{}"
                        
                        # Check for infinite loop: same tool with same args called repeatedly
                        tool_call_key = (tool_name or "", tool_args_raw)
                        if tool_call_key in recent_tool_calls[-3:]:  # Check last 3 calls
                            print(f"WARNING: Detected potential infinite loop - {tool_name} called repeatedly")
                            # Add a message to break the loop
                            messages.append({
                                "role": "tool",
                                "tool_call_id": call.id,
                                "content": f"Error: This tool ({tool_name}) was already called with the same arguments. Please provide a different approach or use the previous result.",
                            })
                            continue
                        
                        recent_tool_calls.append(tool_call_key)
                        if len(recent_tool_calls) > 10:  # Keep only last 10
                            recent_tool_calls.pop(0)
                        
                        print("Tool call:", call)
                        print("Tool name:", tool_name)
                        print("Tool arguments:", tool_args_raw)
                        try:
                            tool_args = json.loads(tool_args_raw or "{}")
                        except Exception:
                            tool_args = {}
                        if not tool_name:
                            continue
                        result_content = await self._call_mcp_tool_and_format(tool_name, tool_args)
                        print(f"Tool result ({tool_name}): {result_content[:100]}...")  # Debug: show first 100 chars
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": result_content,
                        })
                    # Continue the loop to get the final response after tool execution
                    continue

                # No tool calls: return accumulated text
                joined = "\n".join(final_text)
                print("Response:", joined)
                return joined

            return "\n".join(final_text)
        except Exception as e:  # noqa: PERF203
            print("Error:", e)
            return f"Error: {e}"

    async def chat_loop(self) -> None:
        import sys

        loop = asyncio.get_event_loop()
        print("\nMCP Client Started!")
        print("Type your queries or 'quit' to exit.")
        print("Type './<prompt_name>' to add a prompt to the context.")

        while True:
            sys.stdout.write("\nQuery: ")
            sys.stdout.flush()
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:
                break
            message = line.rstrip("\n")
            trimmed = message.strip()
            if message.lower() == "quit":
                break
            if trimmed.startswith("./"):
                prompt_name = trimmed[2:].strip()
                if not prompt_name:
                    print("Please specify a prompt name after './'")
                    continue
                try:
                    await self._add_prompt_to_context_by_name(prompt_name)
                    print(f"Added prompt to context: {prompt_name}")
                except Exception as e:  # noqa: PERF203
                    print(str(e))
                continue
            response = await self.process_query(message)
            print("\n" + response)

    async def cleanup(self) -> None:
        if self.session_group and self.session:
            await self.session_group.disconnect_from_server(self.session)

async def run_cli() -> None:
    import logging

    level = getattr(logging, MCP_LOG_LEVEL, logging.DEBUG)
    logging.basicConfig(level=level)
    logging.getLogger("httpx").setLevel(level)
    logging.getLogger("mcp").setLevel(level)
    client = MCPClient()
    try:
        await client.connect_to_server()
        await client.chat_loop()
    except Exception as e:
        print("Error:", e)
    finally:
        await client.cleanup()


