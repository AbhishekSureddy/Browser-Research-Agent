"""
dispatcher.py — Maps tool names to implementations and handles execution.

This is what LangChain's ToolExecutor does under the hood. Building it yourself
teaches you the exact contract between Claude and your code.

KEY LESSONS:
- Always validate tool names before dispatching
- Always catch exceptions — a crashing tool shouldn't crash your agent
- Always return JSON-serializable results
- Return errors as structured data, not exceptions — Claude can recover
"""

import json
import traceback
from typing import Any

from tools import web_search, fetch_page, save_finding


# ─────────────────────────────────────────────
# TOOL REGISTRY
# ─────────────────────────────────────────────

# Map tool names to their implementation functions
TOOL_REGISTRY: dict[str, callable] = {
    "web_search": web_search,
    "fetch_page": fetch_page,
    "save_finding": save_finding,
}


# ─────────────────────────────────────────────
# DISPATCHER
# ─────────────────────────────────────────────

def dispatch_tool(tool_name: str, tool_input: dict[str, Any]) -> str:
    """
    Execute a tool call and return the result as a JSON string.
    
    This function is the bridge between Claude's structured tool_use request
    and your actual Python functions. It handles:
    - Unknown tool names (returns an error Claude can work with)
    - Exceptions during execution (catches and returns error info)
    - Serialization (always returns a JSON string)
    
    Args:
        tool_name: The name field from Claude's tool_use block
        tool_input: The input dict from Claude's tool_use block
    
    Returns:
        JSON string with the tool's result or an error message
    """
    
    # 1. Check if we know this tool
    if tool_name not in TOOL_REGISTRY:
        return json.dumps({
            "error": f"Unknown tool: '{tool_name}'. Available tools: {list(TOOL_REGISTRY.keys())}"
        })
    
    # 2. Get the function
    func = TOOL_REGISTRY[tool_name]
    
    # 3. Execute with error handling
    try:
        result = func(**tool_input)
        return json.dumps(result, default=str)
    
    except TypeError as e:
        # This catches missing/extra arguments — Claude sometimes
        # sends malformed inputs, especially with complex schemas
        return json.dumps({
            "error": f"Invalid arguments for tool '{tool_name}': {str(e)}",
            "received_args": list(tool_input.keys()),
            "hint": "Check the tool's input_schema for required parameters."
        })
    
    except Exception as e:
        # Catch-all: return error info so Claude can decide what to do.
        # In production, you'd also log this with structured logging.
        return json.dumps({
            "error": f"Tool execution failed: {str(e)}",
            "tool": tool_name,
            "traceback": traceback.format_exc()[-500:]  # Last 500 chars
        })


def dispatch_all(tool_calls: list[dict]) -> list[dict]:
    """
    Execute multiple tool calls and return formatted tool_result blocks.
    
    Claude can request multiple tools in a single response (parallel tool use).
    This function executes all of them and formats the results for the API.
    
    Args:
        tool_calls: List of dicts with 'id', 'name', and 'input' keys
    
    Returns:
        List of tool_result content blocks ready to append to messages
    """
    results = []
    
    for call in tool_calls:
        result_content = dispatch_tool(call["name"], call["input"])
        
        results.append({
            "type": "tool_result",
            "tool_use_id": call["id"],      # MUST match the tool_use id
            "content": result_content        # The actual result
        })
    
    return results
