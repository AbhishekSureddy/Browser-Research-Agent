# Build a raw research agent with tool calling — no frameworks

This guide walks you through building a research agent from scratch using only the Anthropic Python SDK. No LangChain, no LangGraph, no abstractions. You'll understand every piece of the agent loop by the end.

## What you'll build

A research agent that can:
- Search the web for information
- Fetch and read web pages
- Synthesize findings into a structured research report
- Handle errors, retries, and malformed tool calls gracefully

## Prerequisites

```bash
pip install anthropic httpx
```

You'll need an Anthropic API key. Set it as an environment variable:

```bash
export ANTHROPIC_API_KEY="your-key-here"
```

---

## Architecture overview

```
User query
    │
    ▼
┌──────────────────────────┐
│   AGENT LOOP (while)     │
│                          │
│  1. Send messages to API │
│  2. Check stop_reason    │
│     ├─ "end_turn" → done │
│     └─ "tool_use" → ...  │
│        3. Parse tool_use │
│        4. Execute tool   │
│        5. Build result   │
│        6. Append to msgs │
│        7. Loop back to 1 │
└──────────────────────────┘
    │
    ▼
Final response
```

The core insight: Claude doesn't execute tools. It emits a structured request 
(a `tool_use` block) saying "I want to call this function with these arguments." 
Your code executes it, then sends the result back. This loop continues until 
Claude says it's done (`stop_reason: "end_turn"`).

---

## Step-by-step breakdown

### Step 1: Define your tools (the contract)

Tools are JSON schemas that tell Claude what's available. Each tool needs:
- `name`: identifier Claude uses to call it
- `description`: helps Claude decide WHEN to use the tool (this matters a lot)
- `input_schema`: JSON Schema defining the parameters

See `tools.py` for the tool definitions and implementations.

### Step 2: Build the tool dispatcher

The dispatcher maps tool names to actual Python functions. This is what 
frameworks like LangChain abstract — and why building it yourself teaches you 
what they're doing under the hood.

See `dispatcher.py` for the implementation.

### Step 3: Build the agent loop

This is the heart of the agent. The loop:
1. Sends messages to the API
2. Checks `stop_reason`
3. If `"tool_use"`: parses tool calls, executes them, appends results
4. If `"end_turn"`: returns the final response
5. Handles edge cases: max iterations, errors, malformed calls

See `agent.py` for the full implementation.

### Step 4: Run it

```bash
python main.py "What are the latest developments in AI agents in 2026?"
```

---

## Key concepts you should internalize

### The `stop_reason` field
- `"end_turn"`: Claude is done, the last text block is the final answer
- `"tool_use"`: Claude wants to call one or more tools — you MUST execute them
- `"max_tokens"`: Response was cut off (increase max_tokens or handle gracefully)

### The `content` array
Claude's response is NOT a single string. It's an array of content blocks:
```python
response.content = [
    TextBlock(type="text", text="Let me search for that..."),
    ToolUseBlock(type="tool_use", id="toolu_123", name="web_search", input={"query": "..."}),
]
```
Text and tool_use blocks can be interleaved. Always iterate the full array.

### The `tool_use_id`
Every tool call has a unique ID. When you send results back, you MUST match 
the ID. This is how Claude knows which result corresponds to which call.

### `tool_choice` parameter
- `{"type": "auto"}` (default): Claude decides whether to use tools
- `{"type": "any"}`: Force Claude to use at least one tool
- `{"type": "tool", "name": "web_search"}`: Force a specific tool

### Parallel tool calls
Claude can emit multiple `tool_use` blocks in a single response. Your dispatcher 
should handle all of them before sending results back. See how `agent.py` 
iterates over all content blocks.

---

## What to build next

1. **Add streaming**: Use `client.messages.stream()` to get real-time output 
   while tools execute. Streaming + tool calls is tricky — the stream emits 
   `content_block_start` and `content_block_delta` events you need to accumulate.

2. **Add prompt caching**: Put your system prompt and tool definitions in a 
   cached prefix to cut costs ~90% on repeated calls. Use 
   `cache_control: {"type": "ephemeral"}` on the system message.

3. **Add cost tracking**: Log `response.usage.input_tokens` and 
   `response.usage.output_tokens` per iteration to understand spend.

4. **Add evals**: Build a golden dataset of queries with expected outputs, 
   then run your agent against it and grade with an LLM-as-judge.

5. **Then try LangGraph**: Now that you understand the loop, frameworks make 
   sense. You'll know exactly what `create_react_agent()` is abstracting.
