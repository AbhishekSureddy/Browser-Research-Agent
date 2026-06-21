"""
main.py — Entry point for the research agent.

Usage:
    python main.py "your research question here"
    python main.py  # runs with a default example query
"""

import sys
from agent import run_agent


def main():
    # Get query from command line args or use a default
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
    else:
        query = "What are the latest developments in AI agents and agentic frameworks in 2026?"
    
    print("╔" + "═" * 58 + "╗")
    print("║  Research Agent (Raw SDK — No Frameworks)               ║")
    print("╚" + "═" * 58 + "╝")
    print(f"\nQuery: {query}")
    print(f"{'─' * 60}")
    
    # Run the agent
    report = run_agent(query, verbose=True)
    
    # Print the final report
    print(f"\n{'━' * 60}")
    print("  FINAL REPORT")
    print(f"{'━' * 60}\n")
    print(report)


if __name__ == "__main__":
    main()
