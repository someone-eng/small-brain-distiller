---
name: retrieval-routing
description: Decide which retrieval strategy to use based on query type and available sources
type: skill
---

# Retrieval Routing

Route incoming queries to the optimal retrieval backend based on query characteristics.

## Decision Matrix

| Query Type | Primary Source | Fallback | Notes |
|---|---|---|---|
| Factual lookup | Vector store (embeddings) | Web search | Check recency requirements |
| Code search | AST-based grep | Vector store | Prefer exact match for symbols |
| Conversational context | Session history | Memory cards | Last 5 turns first |
| Domain knowledge | Knowledge base | Web search | Verify source tier |

## Rules

1. **Recency check**: If the query mentions "latest", "recent", "today", or "current", prefer live sources (web, git log) over static indexes.
2. **Specificity check**: If the query names a specific file, function, or variable, use exact search (grep/glob) before semantic search.
3. **Scope check**: If the query is about the current project, search local first. If about general knowledge, go to web/KB.
4. **Cost check**: Prefer cheaper retrieval methods when confidence is similar. Vector search < Web API < LLM re-ranking.

## Examples

Query: "What does the authenticate() function do?"
→ Route: Code search (grep for `def authenticate`) → Read file → Respond

Query: "What's the latest guidance on HIPAA compliance for AI systems?"
→ Route: Web search (recency signal) → Extract → Summarize

Query: "Didn't we decide to use Redis for caching last week?"
→ Route: Session history → Memory cards → decisions-log.md
