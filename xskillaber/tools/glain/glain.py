"""Glain context engine tool."""

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
	docid:
	name:
	description: >
	version: 0.0.0.0.0.0
	authority: filesystem
	security: seclvl2
	<(WT)>: -32
"""
# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt
import json
from typing import Any, Dict, Optional

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from glain import ContextEngine
from xskillaber.tools.base import Tool
from xskillaber.tools.mixins import ToolValidationMixin, ToolSchemaMixin

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


_ACTIONS = """
Actions
-------
query
    Semantic or hybrid search with confidence scores and context overlay.
    Required: text=<query>

add
    Store new document or context with optional metadata.
    Required: text=<content>

associate
    Manually link a query to a specific chunk for improved future retrieval.
    Required: text=<query>, chunk_id=<id>

summarize
    Auto-summarize conversation history or long-term memory.
    Optional: days=<N>

extract_entities
    Auto-tag people, places, organizations, and custom entities from text.
    Required: text=<content>

link_docs
    Detect and link related documents based on semantic similarity.
    Required: doc_id=<id1>, doc_id_b=<id2>

ingest
    Multi-source ingestion from URLs, local files, or external APIs.
    Required: source_type=<type>, source=<path/url>

export
    Export context as markdown, pdf, or json format.
    Required: export_format=<format>, export_path=<path>

get_versions
    Retrieve the version history of a specific document.
    Required: doc_id=<id>

revert
    Revert a document to a specific previous version.
    Required: doc_id=<id>, version=<N>

set_webhook
    Register a webhook trigger based on specific keywords.
    Required: keyword=<word>, webhook_url=<url>

list_webhooks
    List all currently registered keyword webhooks.

set_scheduled_query
    Schedule a periodic context query (e.g., daily or weekly).
    Required: text=<query>, schedule=<cron>

list_scheduled_queries
    List all registered scheduled queries.

get_stats
    Get knowledge base statistics (total docs, chunks, storage).

review_recent
    Review context from the last N days (useful for nightly summaries).
    Optional: days=<N>

update_metadata
    Update document metadata like access control or privacy levels.
    Required: doc_id=<id>, metadata=<dict>

graph_add
    Add documents and extracted entities to SQuirL knowledge graph.
    Required: doc_id=<id>

graph_related
    Retrieve related entities from the SQuirL knowledge graph.
    Required: entity=<name>

graph_paths
    Find relationship paths between two entities in the graph.
    Required: entity=<name1>, entity_b=<name2>
"""


# Action handlers as methods for clarity
def _query_action(self, text, metadata_filter, use_hybrid, use_overlay, **kwargs):
    results = self._engine.query(
        text,
        metadata_filter=metadata_filter,
        use_hybrid=use_hybrid,
        use_overlay=use_overlay,
        top_k=3,
    )
    filtered_results = []
    for r in results:
        content = r.get("content", "")
        if not content or len(content) < 50:
            continue
        if content.strip().startswith("{"):
            continue
        skip_patterns = [
            '"document_type"',
            '"pages"',
            '"profile_manager"',
            '"data": {',
            '"meta_data"',
            '"file_path"',
        ]
        if any(p in content[:500] for p in skip_patterns):
            continue
        filtered_results.append(r)
    results = filtered_results
    if not results:
        return f"No relevant results found for query: '{text}'"
    output = [f"Found {len(results)} relevant context chunks for '{text}':\n"]
    for i, res in enumerate(results, 1):
        sim = res.get("similarity")
        conf = f" (Confidence: {sim * 100:.1f}%)" if sim is not None else ""
        output.append(f"{i}. [ID: {res.get('id', 'N/A')}]{conf}\n   {res['content']}\n")
    return "\n".join(output)


def _add_action(self, text, metadata, **kwargs):
    if not text:
        return "Error: 'text' is required for 'add' action."
    doc_id_new = self._engine.add_context(text, metadata=metadata)
    return f"Successfully added context to Glain (Document ID: {doc_id_new})"


def _associate_action(self, text, chunk_id, **kwargs):
    if chunk_id is None:
        return "Error: 'chunk_id' is required for 'associate' action."
    self._engine.assign_query_to_chunk(text, chunk_id=chunk_id)
    return f"Successfully associated query '{text}' with chunk ID {chunk_id}"


def _summarize_action(self, **kwargs):
    self._engine.summarize_conversations()
    return "Context summarization complete. Old conversations condensed into long-term memory."


def _extract_entities_action(self, text, **kwargs):
    if not text:
        return "Error: 'text' is required for 'extract_entities' action."
    processor = self._engine.processor if hasattr(self._engine, "processor") else None
    if processor is None:
        from glain.processor import Processor

        processor = Processor()
    entities = processor.extract_entities(text)
    if not entities:
        return "No entities found."
    return f"Extracted entities:\n{json.dumps(entities, indent=2, ensure_ascii=False)}"


def _link_docs_action(self, doc_id, doc_id_b, **kwargs):
    if doc_id is None or doc_id_b is None:
        return "Error: 'doc_id' and 'doc_id_b' are required for 'link_docs' action."
    self._engine.link_document(doc_id, doc_id_b)
    return f"Documents {doc_id} and {doc_id_b} linked successfully."


def _ingest_action(self, source, source_type, metadata, **kwargs):
    if not source or not source_type:
        return "Error: 'source' and 'source_type' (url/file/api) are required for 'ingest'."
    result = self._engine.ingest(source=source, source_type=source_type, metadata=metadata)
    return f"Ingestion complete: {result}"


def _export_action(self, export_format, export_path, **kwargs):
    docs = self._engine.get_docs()
    if not docs:
        return "No documents to export."
    from glain.exporter import Exporter

    exp = Exporter(docs)
    out_path = export_path or f"glain_export.{export_format}"
    if export_format == "markdown":
        exp.to_markdown(out_path)
    elif export_format == "pdf":
        exp.to_pdf(out_path)
    elif export_format == "json":
        exp.to_json(out_path)
    else:
        return f"Unknown export format: {export_format}"
    return f"Exported {len(docs)} documents to {out_path} ({export_format})"


def _get_versions_action(self, doc_id, **kwargs):
    if doc_id is None:
        return "Error: 'doc_id' is required for 'get_versions' action."
    versions = self._engine.get_document_versions(doc_id)
    if not versions:
        return f"No version history found for document {doc_id}."
    return f"Version history for document {doc_id}:\n{json.dumps(versions, indent=2, default=str)}"


def _revert_action(self, doc_id, version, **kwargs):
    if doc_id is None or version is None:
        return "Error: 'doc_id' and 'version' are required for 'revert' action."
    self._engine.revert_document(doc_id, version)
    return f"Document {doc_id} reverted to version {version}."


def _set_webhook_action(self, keyword, webhook_url, **kwargs):
    if not keyword or not webhook_url:
        return "Error: 'keyword' and 'webhook_url' are required for 'set_webhook'."
    self._engine.db.add_webhook(keyword=keyword, url=webhook_url)
    return f"Webhook registered: keyword='{keyword}' → {webhook_url}"


def _list_webhooks_action(self, **kwargs):
    webhooks = self._engine.db.list_webhooks()
    if not webhooks:
        return "No webhooks registered."
    return f"Registered webhooks:\n{json.dumps(webhooks, indent=2, default=str)}"


def _set_scheduled_query_action(self, text, schedule, **kwargs):
    if not text or not schedule:
        return "Error: 'text' (query) and 'schedule' are required for 'set_scheduled_query'."
    self._engine.db.add_scheduled_query(query=text, schedule=schedule)
    return f"Scheduled query registered: '{text}' @ {schedule}"


def _list_scheduled_queries_action(self, **kwargs):
    queries = self._engine.db.list_scheduled_queries()
    if not queries:
        return "No scheduled queries."
    return f"Scheduled queries:\n{json.dumps(queries, indent=2, default=str)}"


def _get_stats_action(self, **kwargs):
    stats = self._engine.get_stats()
    return f"Knowledge base stats:\n{json.dumps(stats, indent=2, default=str)}"


def _review_recent_action(self, days, **kwargs):
    import sqlite3
    from datetime import datetime, timedelta

    since = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    cursor = self._engine.db.conn.cursor()
    cursor.execute(
        """SELECT id, content, metadata, created_at FROM documents 
           WHERE created_at >= ? AND length(content) > 50 
           ORDER BY created_at DESC LIMIT 10""",
        (since,),
    )
    rows = cursor.fetchall()
    if not rows:
        return f"No meaningful documents found from the last {days} days."
    output = [f"Found {len(rows)} relevant documents from the last {days} days:\n"]
    for row in rows:
        doc_id, content, meta, created_at = row
        truncated = content[:200] + ("..." if len(content) > 200 else "")
        output.append(f"[ID: {doc_id} | {created_at}] {truncated}")
    return "\n".join(output)


def _update_metadata_action(self, doc_id, metadata, **kwargs):
    if doc_id is None or not metadata:
        return "Error: 'doc_id' and 'metadata' are required for 'update_metadata'."
    self._engine.update_document_metadata(doc_id, metadata)
    return f"Metadata updated for document {doc_id}: {metadata}"


def _graph_add_action(self, doc_id, **kwargs):
    if doc_id is None:
        return "Error: 'doc_id' is required for 'graph_add'."
    if not self._engine._ensure_graph():
        return "SQuirL graph store not available. Check SQuirL/Graph connection settings."
    doc = self._engine.db.get_document(doc_id)
    if not doc:
        return f"Document {doc_id} not found."
    self._engine.graph.add_document(doc_id, doc.get("metadata", {}))
    from glain.processor import Processor

    proc = Processor()
    entities = proc.extract_entities(doc.get("content", ""))
    if entities:
        self._engine.graph.add_entities(doc_id, entities)
    return f"Document {doc_id} added to knowledge graph with {len(entities) if entities else 0} entities."


def _graph_related_action(self, entity, **kwargs):
    if not entity:
        return "Error: 'entity' is required for 'graph_related'."
    if not self._engine._ensure_graph():
        return "SQuirL graph store not available."
    related = self._engine.graph.get_related_entities(entity)
    if not related:
        return f"No related entities found for '{entity}'."
    return f"Related entities for '{entity}':\n{json.dumps(related, indent=2, default=str)}"


def _graph_paths_action(self, entity, entity_b, **kwargs):
    if not entity or not entity_b:
        return "Error: 'entity' and 'entity_b' are required for 'graph_paths'."
    if not self._engine._ensure_graph():
        return "SQuirL graph store not available."
    # SQuirL doesn't have find_paths, so we do a simple traversal
    related_a = self._engine.graph.get_related_entities(entity)
    related_b = self._engine.graph.get_related_entities(entity_b)

    # Find common entities
    entities_a = {r.get("entity", {}).get("name") for r in related_a if isinstance(r.get("entity"), dict)}
    entities_b = {r.get("entity", {}).get("name") for r in related_b if isinstance(r.get("entity"), dict)}
    common = entities_a & entities_b

    if common:
        return f"Paths between '{entity}' and '{entity_b}' via: {list(common)}"
    return f"No paths found between '{entity}' and '{entity_b}'."


async def _close_context_action(self, task, success, result, entity, doc_id, **kwargs):
    if not task:
        return "Error: 'task' is required for 'close_context'."
    return await self.close_context(task=task, success=success, result=result, entity=entity, linked_doc_id=doc_id)


# Action dispatch table
_ACTIONS_HANDLER = {
    "query": _query_action,
    "add": _add_action,
    "associate": _associate_action,
    "summarize": _summarize_action,
    "extract_entities": _extract_entities_action,
    "link_docs": _link_docs_action,
    "ingest": _ingest_action,
    "export": _export_action,
    "get_versions": _get_versions_action,
    "revert": _revert_action,
    "set_webhook": _set_webhook_action,
    "list_webhooks": _list_webhooks_action,
    "set_scheduled_query": _set_scheduled_query_action,
    "list_scheduled_queries": _list_scheduled_queries_action,
    "get_stats": _get_stats_action,
    "review_recent": _review_recent_action,
    "update_metadata": _update_metadata_action,
    "graph_add": _graph_add_action,
    "graph_related": _graph_related_action,
    "graph_paths": _graph_paths_action,
    "close_context": _close_context_action,
}


class ExperienceTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """
    Tool to manage and query past agent experiences.
    Allows the agent to search for relevant lessons learned in the past.
    """

    def __init__(self, experience_store: Any):
        self._store = experience_store
        super().__init__()

    @property
    def name(self) -> str:
        return "experience"

    @property
    def description(self) -> str:
        return (
            "Search or add past experiences to the continuous learning module. "
            "Actions: search, add. "
            "Helps to recall past solutions and reflections for similar tasks."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["search", "add"],
                    "description": "Action to perform.",
                },
                "query": {
                    "type": "string",
                    "description": "The search query for 'search' action.",
                },
                "task": {
                    "type": "string",
                    "description": "The task description for 'add' action.",
                },
                "action_taken": {
                    "type": "string",
                    "description": "The action taken for 'add' action.",
                },
                "observation": {
                    "type": "string",
                    "description": "The observation/outcome for 'add' action.",
                },
                "reflection": {
                    "type": "string",
                    "description": "The reflection/lesson for 'add' action.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default: 3).",
                },
            },
            "required": ["action"],
        }

    async def execute(
        self,
        action: str,
        query: Optional[str] = None,
        task: Optional[str] = None,
        action_taken: Optional[str] = None,
        observation: Optional[str] = None,
        reflection: Optional[str] = None,
        top_k: int = 3,
        **kwargs: Any,
    ) -> str:
        if action == "search":
            if not query:
                return "Error: 'query' is required for 'search' action."
            results = self._store.retrieve_relevant_experiences(query, top_k=top_k)
            if not results:
                return f"No relevant experiences found for '{query}'."
            return f"Relevant experiences found:\n\n{results}"

        elif action == "add":
            if not all([task, action_taken, observation, reflection]):
                return "Error: 'task', 'action_taken', 'observation', and 'reflection' are required for 'add' action."
            self._store.add_experience(task, action_taken, observation, reflection)
            return "Successfully added new experience to the learning module."

        return f"Unknown action: {action}"


class GlainTool(Tool, ToolValidationMixin, ToolSchemaMixin):
    """
    Tool to interact with the Glain context engine.

    Provides capabilities to add context and query stored documents
    using hybrid search (Vector + Full-Text Search), entity extraction,
    cross-document linking, time-weighting, webhook triggers, scheduled queries,
    multi-source ingestion, export formats, confidence scores, version control,
    access control, and SQuirL knowledge graph integration.
    """

    def __init__(
        self,
        db_path: str = "glain.db",
        device: str = "auto",
        model_name: str = "all-MiniLM-L6-v2",
        use_hybrid: bool = True,
        use_overlay: bool = False,
    ):
        self._engine = ContextEngine(db_path=db_path, device=device, model_name=model_name)
        self._default_use_hybrid = use_hybrid
        self._default_use_overlay = use_overlay

    @property
    def name(self) -> str:
        return "glain"

    @property
    def description(self) -> str:
        return (
            "Interact with the Glain context engine for long-term knowledge management. "
            "Use it to query, add, summarize, and manage knowledge storage and graphs.\n\n" + _ACTIONS
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": (
                        "Action to perform. One of: query, add, associate, "
                        "summarize, extract_entities, link_docs, ingest, export, "
                        "get_versions, revert, set_webhook, list_webhooks, "
                        "set_scheduled_query, list_scheduled_queries, get_stats, "
                        "review_recent, update_metadata, graph_add, graph_related, "
                        "graph_paths."
                    ),
                },
                "text": {
                    "type": "string",
                    "description": "Text to search, store, summarize, or extract entities from.",
                },
                "days": {
                    "type": "integer",
                    "description": "Number of days for 'review_recent' action (default: 14).",
                    "default": 14,
                },
                "metadata": {
                    "type": "object",
                    "description": "Metadata for 'add' or 'update_metadata' (e.g., source, importance, access_level).",
                },
                "metadata_filter": {
                    "type": "object",
                    "description": "Metadata filter for 'query' action.",
                },
                "use_hybrid": {
                    "type": "boolean",
                    "description": "Use hybrid search (Vector + FTS5) for 'query'. Defaults to True.",
                    "default": True,
                },
                "use_overlay": {
                    "type": "boolean",
                    "description": "Use Query Context Overlay for 'query'. Defaults to False.",
                    "default": False,
                },
                "chunk_id": {
                    "type": "integer",
                    "description": "Chunk ID for 'associate' action.",
                },
                "doc_id": {
                    "type": "integer",
                    "description": "Document ID for 'get_versions', 'revert', 'update_metadata', 'link_docs', 'graph_add'.",
                },
                "doc_id_b": {
                    "type": "integer",
                    "description": "Second document ID for 'link_docs' action.",
                },
                "version": {
                    "type": "integer",
                    "description": "Version number for 'revert' action.",
                },
                "source_type": {
                    "type": "string",
                    "enum": ["url", "file", "api"],
                    "description": "Source type for 'ingest' action.",
                },
                "source": {
                    "type": "string",
                    "description": "URL, file path, or API endpoint for 'ingest' action.",
                },
                "export_format": {
                    "type": "string",
                    "enum": ["markdown", "pdf", "json"],
                    "description": "Export format for 'export' action.",
                },
                "export_path": {
                    "type": "string",
                    "description": "Output file path for 'export' action.",
                },
                "keyword": {
                    "type": "string",
                    "description": "Keyword to watch for 'set_webhook' action.",
                },
                "webhook_url": {
                    "type": "string",
                    "description": "Callback URL for 'set_webhook' action.",
                },
                "schedule": {
                    "type": "string",
                    "description": "Cron expression or interval for 'set_scheduled_query' action.",
                },
                "entity": {
                    "type": "string",
                    "description": "Entity name for 'graph_related' or start entity for 'graph_paths'.",
                },
                "entity_b": {
                    "type": "string",
                    "description": "End entity for 'graph_paths' action.",
                },
                "task": {
                    "type": "string",
                    "description": "Task description for 'close_context' action.",
                },
                "success": {
                    "type": "boolean",
                    "description": "Whether the task succeeded (for 'close_context').",
                },
                "result": {
                    "type": "string",
                    "description": "Result/outcome of the task (for 'close_context').",
                },
            },
            "required": ["action"],
        }

    async def execute(
        self,
        action: str,
        text: str = "",
        metadata: dict[str, Any] | None = None,
        metadata_filter: dict[str, Any] | None = None,
        use_hybrid: bool = True,
        use_overlay: bool = False,
        days: int = 14,
        chunk_id: int | None = None,
        doc_id: int | None = None,
        doc_id_b: int | None = None,
        version: int | None = None,
        source_type: str | None = None,
        source: str | None = None,
        export_format: str = "markdown",
        export_path: str | None = None,
        keyword: str | None = None,
        webhook_url: str | None = None,
        schedule: str | None = None,
        entity: str | None = None,
        entity_b: str | None = None,
        # Context closure parameters
        task: str = "",
        success: bool = True,
        result: str = "",
        **kwargs: Any,
    ) -> str:
        """Execute a Glain action using the dispatch table."""
        try:
            handler = _ACTIONS_HANDLER.get(action)
            if handler:
                import inspect

                if inspect.iscoroutinefunction(handler):
                    return await handler(
                        self,
                        text=text,
                        metadata=metadata,
                        metadata_filter=metadata_filter,
                        use_hybrid=use_hybrid,
                        use_overlay=use_overlay,
                        days=days,
                        chunk_id=chunk_id,
                        doc_id=doc_id,
                        doc_id_b=doc_id_b,
                        version=version,
                        source_type=source_type,
                        source=source,
                        export_format=export_format,
                        export_path=export_path,
                        keyword=keyword,
                        webhook_url=webhook_url,
                        schedule=schedule,
                        entity=entity,
                        entity_b=entity_b,
                        task=task,
                        success=success,
                        result=result,
                        **kwargs,
                    )
                return handler(
                    self,
                    text=text,
                    metadata=metadata,
                    metadata_filter=metadata_filter,
                    use_hybrid=use_hybrid,
                    use_overlay=use_overlay,
                    days=days,
                    chunk_id=chunk_id,
                    doc_id=doc_id,
                    doc_id_b=doc_id_b,
                    version=version,
                    source_type=source_type,
                    source=source,
                    export_format=export_format,
                    export_path=export_path,
                    keyword=keyword,
                    webhook_url=webhook_url,
                    schedule=schedule,
                    entity=entity,
                    entity_b=entity_b,
                    task=task,
                    success=success,
                    result=result,
                    **kwargs,
                )
            return f"Unknown action: {action}"
        except Exception as e:
            return f"Error interacting with Glain ({action}): {str(e)}"

    async def close_context(
        self,
        task: str,
        success: bool,
        result: str = "",
        entity: str | None = None,
        linked_doc_id: int | None = None,
    ) -> str:
        """
        Automatically store task outcome to Glain for the feedback loop.

        This ties together AXN → MindOT → Execute → Glain storage.

        Args:
            task: Description of what was attempted
            success: Whether the task succeeded
            result: The outcome/result of the task
            entity: Optional entity this relates to (e.g., project name)
            linked_doc_id: Optional doc_id to link this outcome to
        """
        # Build the outcome text
        status = "✅ SUCCESS" if success else "❌ FAILED"
        outcome_text = f"[{status}] {task}"
        if result:
            outcome_text += f"\n\nResult: {result}"

        # Build metadata for the outcome
        metadata = {
            "type": "outcome",
            "task": task,
            "success": success,
            "source": "context_closure",
        }
        if entity:
            metadata["entity"] = entity
        if linked_doc_id:
            metadata["linked_doc_id"] = linked_doc_id

        # Store to Glain
        doc_id = self._engine.add_context(outcome_text, metadata=metadata)

        # Also add to knowledge graph if entity provided and available
        if entity and self._engine._ensure_graph():
            try:
                self._engine.graph.add_entities(doc_id, [entity])
            except OSError:
                pass  # Graph is optional, don't fail the closure

        return f"Context closed: {status} → Document ID: {doc_id}"


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
