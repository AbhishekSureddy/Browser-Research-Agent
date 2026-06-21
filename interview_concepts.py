"""
interview_concepts.py — Things you'll be asked in interviews about tool calling.

This isn't runnable code. It's the conceptual knowledge that separates 
"I followed a tutorial" from "I understand the system." Read through this 
and make sure you can explain each concept cold.
"""


# ─────────────────────────────────────────────
# Q: "Walk me through what happens when Claude makes a tool call"
# ─────────────────────────────────────────────

"""
1. You send a messages.create() request with a tools array and user message.
2. Claude processes the message and decides it needs external data.
3. Claude returns a response with:
   - stop_reason: "tool_use"
   - content: an array containing TextBlock(s) and ToolUseBlock(s)
4. Each ToolUseBlock has:
   - type: "tool_use"
   - id: a unique identifier (e.g., "toolu_01XFkbV...")
   - name: which tool to call
   - input: the arguments as a dict
5. YOUR CODE executes the function.
6. You send the result back as a tool_result in the user role:
   {"type": "tool_result", "tool_use_id": "toolu_01XFkbV...", "content": "..."}
7. Claude processes the result and either:
   - Makes another tool call (stop_reason: "tool_use")
   - Returns a final answer (stop_reason: "end_turn")

KEY INSIGHT: Claude never executes anything. It's always YOUR code running 
the tools. Claude is just deciding WHICH tool to call and WITH WHAT arguments.
"""


# ─────────────────────────────────────────────
# Q: "What's the difference between tool_choice modes?"
# ─────────────────────────────────────────────

"""
tool_choice={"type": "auto"}    → Claude decides. This is the default.
tool_choice={"type": "any"}     → Claude MUST call at least one tool.
tool_choice={"type": "tool", "name": "X"} → Claude MUST call tool X.

When to use "any": First iteration of a search agent — you know it needs 
to search before it can answer.

When to use "tool": When you need a specific action, like forcing 
a final "save_report" call at the end.

Gotcha: "any" and "tool" don't prevent Claude from ALSO emitting text.
It still might say "Let me search for that..." before the tool call.
"""


# ─────────────────────────────────────────────
# Q: "How does streaming interact with tool calls?"
# ─────────────────────────────────────────────

"""
When streaming with client.messages.stream():

1. You get content_block_start events for each block (text or tool_use)
2. For text blocks: content_block_delta events with incremental text
3. For tool_use blocks: input_json_delta events with incremental JSON
4. content_block_stop marks the end of each block
5. message_stop at the very end

The tricky part: you can't execute the tool until you have the FULL input
JSON. So you accumulate the deltas for tool_use blocks, parse the complete
JSON when the block stops, then execute.

This means streaming doesn't actually speed up tool execution — it speeds
up text delivery to the user BETWEEN tool calls. The user sees 
"Let me search for that..." streaming in real-time, but the tool execution 
still waits for the complete input.
"""


# ─────────────────────────────────────────────
# Q: "How do you handle parallel tool calls?"
# ─────────────────────────────────────────────

"""
Claude can emit multiple tool_use blocks in a single response:

response.content = [
    TextBlock("I'll search for both topics simultaneously..."),
    ToolUseBlock(id="t1", name="web_search", input={"query": "AI agents 2026"}),
    ToolUseBlock(id="t2", name="web_search", input={"query": "LangGraph vs CrewAI"}),
]

You MUST execute all of them and return all results in a single user message:

messages.append({"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "t1", "content": "..."},
    {"type": "tool_result", "tool_use_id": "t2", "content": "..."},
]})

You can execute them in parallel (asyncio.gather, ThreadPoolExecutor) 
or sequentially — Claude doesn't care about order, only that every 
tool_use_id gets a corresponding tool_result.

Gotcha: If you disable parallel tool use with 
tool_choice={"type": "auto", "disable_parallel_tool_use": true},
Claude will only emit one tool_use per response. Useful when tools 
have side effects that shouldn't run concurrently.
"""


# ─────────────────────────────────────────────
# Q: "How do you handle errors in tool execution?"
# ─────────────────────────────────────────────

"""
Option 1: Return error as a tool_result (RECOMMENDED)
{
    "type": "tool_result",
    "tool_use_id": "t1",
    "content": '{"error": "Connection timeout after 10s"}',
    "is_error": true   # Optional flag that tells Claude this failed
}

Claude will see the error and adapt — retry with different params, 
try a different tool, or work with what it has.

Option 2: Set is_error to signal failure explicitly
This doesn't change Claude's behavior much but is cleaner semantically.

NEVER DO: Crash your agent on a tool error. Claude is resilient — 
it can work around failures if you let it know what happened.
"""


# ─────────────────────────────────────────────
# Q: "Why does context grow so fast with tool use?"
# ─────────────────────────────────────────────

"""
Every iteration appends:
1. The full assistant response (including tool_use blocks with their JSON inputs)
2. The full tool_result (which can be large — imagine a fetched web page)

After 10 iterations, you might have:
- System prompt: ~500 tokens
- Original query: ~50 tokens
- 10 assistant turns: ~3000 tokens
- 10 tool results: ~15000 tokens (if fetching web pages)
- Total: ~18,550 tokens INPUT per call, and growing

This is why you need:
- max_iterations limits
- Content truncation in tool results (our fetch_page caps at 3000 words)
- Prompt caching (Anthropic's cache_control reduces cost on the static prefix)
- Cost tracking per iteration
- Context window monitoring

In production, you'd implement context compaction — summarizing earlier 
tool results to free up space for new ones.
"""


# ─────────────────────────────────────────────
# Q: "When would you NOT use tool calling?"
# ─────────────────────────────────────────────

"""
- Simple text generation (no external data needed)
- When the model already knows the answer
- When latency is critical (each tool call adds a round trip)
- When you can pre-load all context into the prompt
- For structured extraction: use structured outputs (response_format) 
  instead — it's constrained decoding, not tool calling

Tool calling adds latency, cost, and complexity. Only use it when you 
genuinely need the model to decide WHAT to call and WITH WHAT arguments 
at runtime.
"""


# ─────────────────────────────────────────────
# Q: "What's prompt caching and why does it matter for agents?"
# ─────────────────────────────────────────────

"""
Anthropic's prompt caching lets you mark parts of your request as cacheable.
On the first call, those parts are cached. On subsequent calls, if the 
cached prefix hasn't changed, you pay ~10% of the normal input token cost.

For agents this is huge because:
- Your system prompt is the same every iteration
- Your tool definitions are the same every iteration  
- Earlier messages in the conversation don't change

You can cache the system prompt + tools like this:

system = [
    {
        "type": "text",
        "text": SYSTEM_PROMPT,
        "cache_control": {"type": "ephemeral"}   # Cache this block
    }
]

This can cut agent costs by 50-90% on long research sessions.
The cache lives for 5 minutes, so rapid iteration loops benefit most.
"""
