"""
agent.py — The agentic loop. This is the core of everything.

The loop is deceptively simple:
    while stop_reason == "tool_use":
        execute tools → send results back → repeat

But production agents need to handle:
- Max iteration limits (prevent infinite loops / runaway costs)
- Token tracking (know what you're spending)
- Error recovery (don't crash on one bad tool call)
- Conversation history management (the messages array IS the agent's memory)

This file is the one you should study most carefully. Everything else is plumbing.
"""

import anthropic
from typing import Optional

from tools import TOOL_DEFINITIONS, get_all_findings, clear_findings
from dispatcher import dispatch_all


# ─────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────

MODEL = "claude-opus-4-5"

# Maximum number of loop iterations to prevent runaway agents.
# Each iteration = 1 API call. At ~$0.003/1K input tokens with Sonnet,
# 15 iterations with growing context could cost $0.10-0.50 per query.
MAX_ITERATIONS = 15

SYSTEM_PROMPT = """You are a research agent. Your job is to thoroughly research 
a topic by searching the web, reading relevant pages, and synthesizing your 
findings into a clear, well-sourced report.

## Your workflow:
1. Break the research question into sub-queries
2. Search for each sub-query using web_search
3. Read promising results using fetch_page
4. Save key findings using save_finding
5. Once you have enough information, synthesize everything into a final report

## Guidelines:
- Use 3-5 different search queries to get broad coverage
- Read at least 2-3 full pages for depth
- Save findings as you go — don't try to remember everything
- If a search returns poor results, try rephrasing the query
- If a page fetch fails, try a different source
- Your final report should cite sources and distinguish confirmed facts from claims
- Be honest about what you couldn't find or verify"""


# ─────────────────────────────────────────────
# THE AGENT LOOP
# ─────────────────────────────────────────────

def run_agent(user_query: str, verbose: bool = True) -> str:
    """
    Run the research agent on a query and return the final report.
    
    This is the function that ties everything together. Study the loop
    structure carefully — this is what every framework abstracts.
    
    Args:
        user_query: The research question to investigate
        verbose: If True, print each step as it happens
    
    Returns:
        The final research report as a string
    """
    
    # Initialize the Anthropic client
    client = anthropic.Anthropic()
    
    # Reset findings for a fresh research session
    clear_findings()
    
    # Initialize the message history.
    # This array IS the agent's memory. Every message you append persists
    # across iterations. This is why context windows matter — each iteration
    # adds tool calls and results, growing the context.
    messages = [
        {"role": "user", "content": user_query}
    ]
    
    # Track token usage across the entire run
    total_input_tokens = 0
    total_output_tokens = 0
    
    # ── THE LOOP ──
    for iteration in range(1, MAX_ITERATIONS + 1):
        if verbose:
            print(f"\n{'='*60}")
            print(f"  Iteration {iteration}/{MAX_ITERATIONS}")
            print(f"  Messages in context: {len(messages)}")
            print(f"{'='*60}")
        
        # ── Step 1: Call the API ──
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOL_DEFINITIONS,
                messages=messages,
                # tool_choice defaults to {"type": "auto"} — Claude decides
                # whether to use tools. You can force tool use with:
                # tool_choice={"type": "any"}          # must use some tool
                # tool_choice={"type": "tool", "name": "web_search"}  # must use this one
            )
        except anthropic.APIError as e:
            print(f"  API error: {e}")
            # In production: implement retry with exponential backoff
            # For rate limits (429), the SDK has built-in retry
            raise
        
        # ── Step 2: Track usage ──
        total_input_tokens += response.usage.input_tokens
        total_output_tokens += response.usage.output_tokens
        
        if verbose:
            print(f"  Tokens this call: {response.usage.input_tokens} in / {response.usage.output_tokens} out")
            print(f"  Stop reason: {response.stop_reason}")
        
        # ── Step 3: Check stop reason ──
        if response.stop_reason == "end_turn":
            # Claude is done — extract the final text response
            if verbose:
                print(f"\n  Agent finished after {iteration} iterations")
                print(f"  Total tokens: {total_input_tokens} in / {total_output_tokens} out")
                
                # Rough cost estimate (Sonnet pricing as of 2025)
                est_cost = (total_input_tokens * 3 + total_output_tokens * 15) / 1_000_000
                print(f"  Estimated cost: ${est_cost:.4f}")
            
            # Extract text from the content blocks
            final_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    final_text += block.text
            
            return final_text
        
        elif response.stop_reason == "tool_use":
            # ── Step 4: Parse tool calls ──
            # Claude's response can contain BOTH text and tool_use blocks.
            # The text is Claude "thinking out loud" — useful for debugging.
            tool_calls = []
            
            for block in response.content:
                if block.type == "text" and verbose:
                    # Claude's reasoning before tool calls
                    print(f"\n  Claude: {block.text[:200]}{'...' if len(block.text) > 200 else ''}")
                
                elif block.type == "tool_use":
                    if verbose:
                        input_preview = str(block.input)[:100]
                        print(f"  → Calling: {block.name}({input_preview})")
                    
                    tool_calls.append({
                        "id": block.id,
                        "name": block.name,
                        "input": block.input
                    })
            
            # ── Step 5: Execute tools ──
            tool_results = dispatch_all(tool_calls)
            
            if verbose:
                for result in tool_results:
                    content_preview = result["content"][:150]
                    print(f"  ← Result: {content_preview}...")
            
            # ── Step 6: Append to message history ──
            # CRITICAL: You must append the assistant's response first,
            # then the tool results. The API requires this alternating
            # pattern: user → assistant → user → assistant → ...
            # Tool results go in a "user" role message.
            
            messages.append({
                "role": "assistant",
                "content": response.content     # The full content array with tool_use blocks
            })
            messages.append({
                "role": "user",
                "content": tool_results          # The tool_result blocks
            })
        
        elif response.stop_reason == "max_tokens":
            # The response was cut off. In production, you'd either:
            # 1. Increase max_tokens
            # 2. Ask Claude to continue
            # 3. Summarize what you have and return
            print("  WARNING: Response hit max_tokens limit")
            
            final_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    final_text += block.text
            return final_text + "\n\n[Response was truncated due to length]"
        
        else:
            # Unknown stop reason — shouldn't happen but handle gracefully
            print(f"  Unexpected stop reason: {response.stop_reason}")
            break
    
    # If we hit MAX_ITERATIONS, return whatever we have
    print(f"\n  WARNING: Hit max iterations ({MAX_ITERATIONS})")
    print(f"  Total tokens: {total_input_tokens} in / {total_output_tokens} out")
    
    # Ask Claude to wrap up with what it has
    messages.append({
        "role": "user",
        "content": (
            "You've reached the maximum number of research steps. "
            "Please synthesize your findings so far into a final report, "
            "noting any areas where you weren't able to complete research."
        )
    })
    
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        tools=TOOL_DEFINITIONS,
        messages=messages,
        tool_choice={"type": "auto"},
    )
    
    final_text = ""
    for block in response.content:
        if hasattr(block, "text"):
            final_text += block.text
    
    return final_text
