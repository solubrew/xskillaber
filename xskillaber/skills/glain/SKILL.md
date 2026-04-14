---
name: glain
description: Knowledge base with semantic RAG, hybrid search, entity extraction, knowledge graph, and full context lifecycle management.
---

# Glain

Glain is your long-term context engine. It provides semantic search (RAG), structured storage, entity extraction, cross-document linking, version control, webhooks, scheduled queries, multi-source ingestion, export, access control, and Neo4j knowledge graph integration.

## Actions

### query
Semantic/hybrid search with confidence scores.
```python
glain(action="query", text="project deadline")
glain(action="query", text="deadline", metadata_filter={"source": "meeting_notes"}, use_hybrid=True)
```

### add
Store new document or context.
```python
glain(action="add", text="The project deadline is next Friday.", metadata={"source": "meeting_notes", "importance": "high", "access_level": "private"})
```

### associate
Link a query to a specific chunk for better future retrieval.
```python
glain(action="associate", text="important deadlines", chunk_id=123)
```

### summarize
Auto-condense old conversations into long-term memory.
```python
glain(action="summarize", text="")
```

### extract_entities
Auto-tag people, places, organizations from text.
```python
glain(action="extract_entities", text="Alice met Bob at Google HQ in New York.")
```

### link_docs
Detect and link related documents.
```python
glain(action="link_docs", doc_id=1, doc_id_b=2)
```

### ingest
Multi-source ingestion from URL, file, or API.
```python
glain(action="ingest", source="https://example.com/article", source_type="url", metadata={"source": "web"})
glain(action="ingest", source="/path/to/file.txt", source_type="file")
glain(action="ingest", source="https://api.example.com/data", source_type="api")
```

### export
Export knowledge base as Markdown, PDF, or JSON.
```python
glain(action="export", export_format="markdown", export_path="knowledge.md")
glain(action="export", export_format="json", export_path="knowledge.json")
glain(action="export", export_format="pdf", export_path="knowledge.pdf")
```

### get_versions
Track document change history (version control).
```python
glain(action="get_versions", doc_id=42)
```

### revert
Revert a document to a previous version.
```python
glain(action="revert", doc_id=42, version=2)
```

### set_webhook
Register a keyword webhook trigger — fires when keyword appears in new context.
```python
glain(action="set_webhook", keyword="urgent", webhook_url="https://hooks.example.com/alert")
```

### list_webhooks
List all registered webhook triggers.
```python
glain(action="list_webhooks", text="")
```

### set_scheduled_query
Schedule a periodic context check (heartbeat-style).
```python
glain(action="set_scheduled_query", text="What are the latest project updates?", schedule="0 9 * * *")
```

### list_scheduled_queries
List all scheduled queries.
```python
glain(action="list_scheduled_queries", text="")
```

### get_stats
Get knowledge base statistics (document count, chunk count, etc.).
```python
glain(action="get_stats", text="")
```

### review_recent
Review context from the last N days. Useful for nightly reviews to extract actionable items.
```python
glain(action="review_recent", days=14)
```

### update_metadata
Update document metadata — use for access control and privacy levels.
```python
glain(action="update_metadata", doc_id=42, metadata={"access_level": "confidential", "owner": "alice"})
```

### graph_add
Add a document and its entities to the Neo4j knowledge graph.
```python
glain(action="graph_add", doc_id=42)
```

### graph_related
Get entities related to a given entity in the knowledge graph.
```python
glain(action="graph_related", entity="Alice")
```

### graph_paths
Find relationship paths between two entities in the knowledge graph.
```python
glain(action="graph_paths", entity="Alice", entity_b="Google")
```

## Tips

- Use `add` with `metadata={"access_level": "private"}` to mark sensitive context.
- Use `extract_entities` before `graph_add` to enrich the knowledge graph automatically.
- `query` results include a **Confidence %** score — higher means more relevant.
- `ingest` supports URLs, local files, and API endpoints for automatic knowledge base population.
- `set_webhook` + `set_scheduled_query` enable proactive monitoring without manual queries.
- Neo4j graph actions require `NEO4J_URI`, `NEO4J_USERNAME`, and `NEO4J_PASSWORD` to be set.
