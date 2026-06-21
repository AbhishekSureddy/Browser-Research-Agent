"""
tools.py — Tool definitions and implementations

This is the CONTRACT between your code and Claude. Claude sees the schema
and decides when/how to call each tool. Your implementations do the real work.

KEY LESSON: The 'description' field is essentially a prompt. A vague description
means Claude will misuse the tool. Be specific about what it does, when to use
it, and what it returns.
"""

import httpx
import json
from typing import Any


# ─────────────────────────────────────────────
# TOOL SCHEMAS (what Claude sees)
# ─────────────────────────────────────────────

TOOL_DEFINITIONS = [
    {
        "name": "web_search",
        "description": (
            "Search the web for current information. Use this when you need "
            "to find recent news, facts, or data that you don't already know. "
            "Returns a list of search results with titles, URLs, and snippets. "
            "Use short, specific queries (2-6 words) for best results."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query, 2-6 words, specific and targeted"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "fetch_page",
        "description": (
            "Fetch the full text content of a web page given its URL. "
            "Use this after web_search to read the full content of a promising "
            "result. Returns the page text, truncated to ~3000 words to fit "
            "in context. Only call this on URLs you got from web_search results."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The full URL to fetch (must start with http:// or https://)"
                }
            },
            "required": ["url"]
        }
    },
    {
        "name": "save_finding",
        "description": (
            "Save a key finding or fact from your research. Use this to build "
            "up a structured collection of findings as you research. Each finding "
            "should have a clear topic label and a concise summary. Call this "
            "multiple times as you discover important information."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Short label for this finding (2-5 words)"
                },
                "summary": {
                    "type": "string",
                    "description": "The key fact or insight (1-3 sentences)"
                },
                "source_url": {
                    "type": "string",
                    "description": "URL where this information was found"
                }
            },
            "required": ["topic", "summary"]
        }
    }
]


# ─────────────────────────────────────────────
# TOOL IMPLEMENTATIONS (what actually runs)
# ─────────────────────────────────────────────

# In-memory store for findings (in production, this would be a database)
research_findings: list[dict] = []


def web_search(query: str) -> dict[str, Any]:
    """
    Search the web using DuckDuckGo's HTML endpoint.
    
    In a real production agent, you'd use a proper search API
    (Brave Search, Serper, Tavily, etc.). This is a simple
    demo implementation.
    """
    try:
        print("here...")
        url = "https://html.duckduckgo.com/html/"
        headers = {"User-Agent": "ResearchAgent/1.0"}
        
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, data={"q": query}, headers=headers)
            resp.raise_for_status()
        
        # Simple extraction of results from DDG HTML
        # In production, use a real search API with structured results
        text = resp.text
        results = []
        # Extract result snippets (basic parsing)
        import re
        links = re.findall(
            r'<a[^>]+class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>',
            text
        )
        snippets = re.findall(
            r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
            text
        )
        
        for i, (href, title) in enumerate(links[:5]):
            title_clean = re.sub(r'<[^>]+>', '', title).strip()
            snippet_clean = re.sub(r'<[^>]+>', '', snippets[i]).strip() if i < len(snippets) else ""
            
            # DDG wraps URLs in a redirect — extract the actual URL
            actual_url = href
            if "uddg=" in href:
                import urllib.parse
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                actual_url = parsed.get("uddg", [href])[0]
            
            results.append({
                "title": title_clean,
                "url": actual_url,
                "snippet": snippet_clean
            })
        
        if not results:
            return {"results": [], "note": "No results found. Try a different query."}
        
        return {"results": results}
    
    except httpx.TimeoutException:
        return {"error": "Search timed out. Try again with a simpler query."}
    except Exception as e:
        return {"error": f"Search failed: {str(e)}"}


def fetch_page(url: str) -> dict[str, Any]:
    """
    Fetch and extract text content from a URL.
    Truncates to ~3000 words to avoid blowing up the context window.
    """
    try:
        headers = {
            "User-Agent": "ResearchAgent/1.0 (research purposes)"
        }
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
        
        # Basic HTML to text extraction
        import re
        text = resp.text
        
        # Remove script and style elements
        text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
        
        # Remove HTML tags
        text = re.sub(r'<[^>]+>', ' ', text)
        
        # Clean up whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        # Truncate to ~3000 words
        words = text.split()
        if len(words) > 3000:
            text = ' '.join(words[:3000]) + "\n\n[... content truncated at 3000 words]"
        
        if not text.strip():
            return {"error": "Page returned no readable text content."}
        
        return {"content": text, "url": url, "word_count": len(words)}
    
    except httpx.TimeoutException:
        return {"error": f"Timed out fetching {url}"}
    except httpx.HTTPStatusError as e:
        return {"error": f"HTTP {e.response.status_code} fetching {url}"}
    except Exception as e:
        return {"error": f"Failed to fetch page: {str(e)}"}


def save_finding(topic: str, summary: str, source_url: str = None) -> dict[str, Any]:
    """
    Save a research finding to the in-memory store.
    """
    finding = {
        "id": len(research_findings) + 1,
        "topic": topic,
        "summary": summary,
        "source_url": source_url
    }
    research_findings.append(finding)
    return {
        "status": "saved",
        "finding_id": finding["id"],
        "total_findings": len(research_findings)
    }


def get_all_findings() -> list[dict]:
    """Retrieve all saved findings (used at the end for the report)."""
    return research_findings.copy()


def clear_findings():
    """Reset findings for a new research session."""
    research_findings.clear()
