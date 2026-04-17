"""
ChiefWiggumToolTool - Task Discovery Subagent
Full implementation with Glain integration and LLM analysis
Processes ALL documents by paging through them in chunks of 5
"""

import asyncio
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Generator, Any

# Import from xskillaber modules
import sys
import logging

from xskillaber.skills.ollama import Ollama

OLLAMA_AVAILABLE = True


# Configuration
DEFAULT_CONFIG = {
    "glain_db": "/home/solubrew/.xskillaber/workspace/glain.db",
    "discovery_interval": 60,
    "date_chunk_days": 7,
    "days_back": 14,
    "llm_batch_size": 5,
    "oldest_first": True,
    "confidence_threshold": 0.3,
}

# Debug log file
DEBUG_LOG_FILE = "/home/solubrew/.xskillaber/workspace/memory/chiefwiggum_debug.jsonl"


class ChiefWiggumTool:
    """
    Task discovery subagent that:
    1. Queries Glain by date (oldest first)
    2. Collects ALL documents first
    3. Pages through documents in chunks of 5
    4. Uses LLM for semantic analysis to identify tasks
    5. Processes and tracks discovered tasks
    """

    def __init__(self, config: Optional[Dict] = None):
        """Initialize ChiefWiggumTool with configuration"""
        self.config = {**DEFAULT_CONFIG, **(config or {})}

        # State
        self.tasks_found: List[Dict] = []
        self.discovery_count = 0
        self.last_discovery: Optional[datetime] = None
        self.running = False

        # Paths
        self.glain_db = Path(self.config["glain_db"])

        # LLM clients
        self._ollama = None

    @property
    def ollama(self):
        """Lazy load Ollama"""
        if self._ollama is None and OLLAMA_AVAILABLE:
            try:
                self._ollama = Ollama()
            except Exception as e:
                logger.warning(f"[ChiefWiggumTool] Ollama not available: {e}")
        return self._ollama

    # ==================== LLM SEMANTIC ANALYSIS ====================

    async def analyze_with_llm(self, documents: List[Dict]) -> List[Dict]:
        """
        Use LLM for semantic analysis to identify tasks in documents
        Tries Ollama first, then main LLM, then keyword fallback
        """
        if not documents:
            return []

        identified_tasks = []

        # Try Ollama first
        if self.ollama:
            try:
                identified_tasks = await self._analyze_with_ollama(documents)
                if identified_tasks:
                    return identified_tasks
            except Exception as e:
                logger.warning(f"[ChiefWiggumTool] Ollama analysis failed: {e}")

        # Try main LLM via ZMQ
        try:
            identified_tasks = await self._analyze_with_main_llm(documents)
            if identified_tasks:
                return identified_tasks
        except Exception as e:
            logger.warning(f"[ChiefWiggumTool] Main LLM not available: {e}")

        # Fallback to keyword matching
        return self._keyword_fallback(documents)

    async def _analyze_with_ollama(self, documents: List[Dict]) -> List[Dict]:
        """Use local Ollama for semantic analysis"""
        tasks = []

        for doc in documents:
            content = doc.get("content", "")

            prompt = f"""You are a task identification system. Analyze this document and determine if it contains task-related information.

Look for:
- Task IDs (e.g., task_001, PIPELINE_001, SYS_001)
- Task status (TODO, BACKLOG, IN_PROGRESS, BLOCKED, DONE, STALLED, WAITING)
- Task titles and descriptions
- Priority levels (P0, P1, P2, P3)

Return ONLY a JSON object with these fields:
{{
    "is_task": true or false,
    "task_id": "the task ID if found, otherwise null",
    "task_title": "title or description if found, otherwise null", 
    "status": "TODO, BACKLOG, IN_PROGRESS, BLOCKED, DONE, STALLED, or WAITING, otherwise null",
    "priority": "P0 or P1 or P2 or P3, otherwise null",
    "confidence": 0.0 to 1.0
}}

Document content:
{content[:2000]}"""

            try:
                result = await self.ollama.generate(prompt)

                # Parse JSON from response
                analysis = self._parse_llm_response(result)

                threshold = self.config.get("confidence_threshold", 0.3)
                if (
                    analysis
                    and analysis.get("is_task")
                    and analysis.get("confidence", 0) > threshold
                ):
                    tasks.append(
                        {
                            "task_id": analysis.get("task_id"),
                            "title": analysis.get("task_title"),
                            "status": analysis.get("status"),
                            "priority": analysis.get("priority"),
                            "confidence": analysis.get("confidence"),
                            "source_doc_id": doc.get("id"),
                            "content": content[:500],
                        }
                    )
            except Exception as e:
                logger.warning(
                    f"[ChiefWiggumTool] Ollama error on doc {doc.get('id')}: {e}"
                )

        return tasks

    async def _analyze_with_main_llm(self, documents: List[Dict]) -> List[Dict]:
        """Use main LLM via ZMQ for semantic analysis"""
        import zmq

        tasks = []
        batch_size = self.config.get("llm_batch_size", 5)

        context = zmq.Context()
        socket = context.socket(zmq.REQ)
        socket.setsockopt(zmq.RCVTIMEO, 10000)  # 10s timeout

        try:
            socket.connect("tcp://localhost:40413")

            # Process in batches
            for i in range(0, len(documents), batch_size):
                batch = documents[i : i + batch_size]

                prompt = f"""Analyze these {len(batch)} documents and identify task-related information.

For each document return a JSON object with:
- is_task: boolean
- task_id: string or null  
- task_title: string or null
- status: TODO/BACKLOG/IN_PROGRESS/BLOCKED/DONE or null
- priority: P0/P1/P2/P3 or null
- confidence: 0.0-1.0

Documents:
{json.dumps([{"id": d.get("id"), "content": d.get("content", "")[:1000]} for d in batch])}

Return ONLY a JSON array of results."""

                socket.send_json({"type": "llm_request", "prompt": prompt})
                response = socket.recv_json()

                results = self._parse_llm_response(response.get("text", "[]"))

                threshold = self.config.get("confidence_threshold", 0.3)
                if isinstance(results, list):
                    for r in results:
                        if r.get("is_task") and r.get("confidence", 0) > threshold:
                            tasks.append(
                                {
                                    "task_id": r.get("task_id"),
                                    "title": r.get("task_title"),
                                    "status": r.get("status"),
                                    "priority": r.get("priority"),
                                    "confidence": r.get("confidence"),
                                }
                            )

                await asyncio.sleep(0.3)  # Rate limit

        except Exception as e:
            logger.warning(f"[ChiefWiggumTool] Main LLM error: {e}")
        finally:
            socket.close()
            context.term()

        return tasks

    def _parse_llm_response(self, response: str) -> Any:
        """Parse JSON from LLM response"""
        if not response:
            return None

        # Try direct JSON parse
        try:
            return json.loads(response)
        except (json.JSONDecodeError, ValueError):
            pass

        # Try to extract JSON from text
        try:
            # Look for JSON in markdown code blocks
            match = re.search(r"```json\s*(.*?)\s*```", response, re.DOTALL)
            if match:
                return json.loads(match.group(1))

            # Look for any JSON object/array
            match = re.search(r"(\[[\s\S]*\]|\{[\s\S]*\})", response)
            if match:
                return json.loads(match.group(1))
        except (json.JSONDecodeError, ValueError):
            pass

        return None

    def _log_llm_interaction(
        self, page_num: int, documents: List[Dict], response: Any, tasks: List[Dict]
    ):
        """Log LLM input/output to file for debugging"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "page": page_num,
            "num_docs": len(documents),
            "documents_preview": [
                {"id": d.get("id"), "content": d.get("content", "")[:200]}
                for d in documents[:3]
            ],
            "response": response,
            "tasks_found": len(tasks),
            "tasks": tasks,
        }

        debug_file = Path(DEBUG_LOG_FILE)
        with open(debug_file, "a") as f:
            f.write(json.dumps(log_entry) + "\n")

        logger.warning(f"[ChiefWiggumTool] Debug logged to {debug_file}")

    def _keyword_fallback(self, documents: List[Dict]) -> List[Dict]:
        """Fallback to keyword matching if LLM unavailable"""
        task_patterns = [
            r"(task_[a-zA-Z0-9_]+)",
            r"(PIPELINE_[A-Z0-9_]+)",
            r"(SYS_[A-Z0-9_]+)",
            r"(AXN_[A-Z0-9_]+)",
            r"(SYS_P\d+)",
        ]

        status_keywords = {
            "TODO": "TODO",
            "BACKLOG": "BACKLOG",
            "IN_PROGRESS": "IN_PROGRESS",
            "BLOCKED": "BLOCKED",
            "DONE": "DONE",
            "STALLED": "STALLED",
            "WAITING": "WAITING",
        }

        priority_keywords = {
            "P0": "P0",
            "P1": "P1",
            "P2": "P2",
            "P3": "P3",
        }

        tasks = []

        for doc in documents:
            content = doc.get("content", "")

            # Find task ID
            task_id = None
            for pattern in task_patterns:
                match = re.search(pattern, content)
                if match:
                    task_id = match.group(1)
                    break

            # Find status
            status = None
            for kw, val in status_keywords.items():
                if kw in content.upper():
                    status = val
                    break

            # Find priority
            priority = None
            for kw, val in priority_keywords.items():
                if kw in content.upper():
                    priority = val
                    break

            if task_id or status:
                tasks.append(
                    {
                        "task_id": task_id,
                        "title": content[:100],
                        "status": status,
                        "priority": priority,
                        "confidence": 0.3 if task_id else 0.1,
                        "source_doc_id": doc.get("id"),
                        "content": content[:500],
                    }
                )

        return tasks

    # ==================== GLAIN QUERY ====================

    def query_glain_by_date(
        self, start_date: datetime, end_date: datetime
    ) -> List[Dict]:
        """Query Glain SQLite database for documents in date range"""
        results = []

        if not self.glain_db.exists():
            logger.warning(f"[ChiefWiggumTool] Glain DB not found: {self.glain_db}")
            return results

        try:
            conn = sqlite3.connect(str(self.glain_db))
            conn.row_factory = sqlite3.Row

            cursor = conn.execute(
                """
                SELECT id, content, metadata, created_at, updated_at
                FROM chunks
                WHERE created_at >= ? AND created_at <= ?
                ORDER BY created_at ASC
            """,
                (start_date.isoformat(), end_date.isoformat()),
            )

            for row in cursor.fetchall():
                results.append(
                    {
                        "id": row["id"],
                        "content": row["content"],
                        "metadata": (
                            json.loads(row["metadata"]) if row["metadata"] else {}
                        ),
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                    }
                )

            conn.close()

        except Exception as e:
            logger.warning(f"[ChiefWiggumTool] Glain query error: {e}")

        return results

    # ==================== DATE CHUNKING ====================

    def get_date_chunks(self) -> Generator[tuple, None, None]:
        """
        Generate date range chunks (oldest first by default)
        Yields: (start_datetime, end_datetime)
        """
        days_back = self.config.get("days_back", 14)
        chunk_days = self.config.get("date_chunk_days", 7)
        oldest_first = self.config.get("oldest_first", True)

        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)

        if not oldest_first:
            # Swap to newest first
            start_date, end_date = end_date, start_date
            current = end_date
            while current > start_date:
                chunk_start = current - timedelta(days=chunk_days)
                if chunk_start < start_date:
                    chunk_start = start_date
                yield (chunk_start, current)
                current = chunk_start
        else:
            current = start_date
            while current < end_date:
                chunk_end = current + timedelta(days=chunk_days)
                if chunk_end > end_date:
                    chunk_end = end_date
                yield (current, chunk_end)
                current = chunk_end

    # ==================== TASK DISCOVERY ====================

    async def discover_tasks(self) -> List[Dict]:
        """
        Full discovery cycle:
        1. Collect ALL documents from ALL date chunks
        2. Page through documents in chunks of 5
        3. Use LLM to identify tasks from each page
        4. Deduplicate and return
        """
        logger.warning(f"[ChiefWiggumTool] Starting task discovery...")

        all_documents = []

        # Step 1: Collect ALL documents from ALL date chunks
        for chunk_num, (start_date, end_date) in enumerate(self.get_date_chunks()):
            logger.warning(
                f"[ChiefWiggumTool] Chunk {chunk_num + 1}: {start_date.date()} -> {end_date.date()}"
            )

            # Query Glain
            documents = self.query_glain_by_date(start_date, end_date)
            logger.warning(
                f"[ChiefWiggumTool] Found {len(documents)} documents in chunk"
            )

            all_documents.extend(documents)
            await asyncio.sleep(0.5)

        logger.warning(
            f"[ChiefWiggumTool] Total documents to process: {len(all_documents)}"
        )

        # Step 2: Page through ALL documents in chunks of 5
        all_tasks = []
        page_size = self.config.get("llm_batch_size", 5)
        total_pages = (len(all_documents) + page_size - 1) // page_size

        logger.warning(
            f"[ChiefWiggumTool] Processing {total_pages} pages (5 docs each)..."
        )

        for page_num in range(total_pages):
            start_idx = page_num * page_size
            end_idx = start_idx + page_size
            page_docs = all_documents[start_idx:end_idx]

            # Log progress every 50 pages
            if page_num % 50 == 0:
                logger.warning(
                    f"[ChiefWiggumTool] Processing page {page_num + 1}/{total_pages}"
                )

            # Analyze this page with LLM
            tasks = await self.analyze_with_llm(page_docs)

            # Log LLM interaction for debugging
            self._log_llm_interaction(page_num, page_docs, "LLM_RESPONSE", tasks)

            all_tasks.extend(tasks)

            # Small delay to avoid overwhelming LLM
            await asyncio.sleep(0.3)

        logger.warning(f"[ChiefWiggumTool] LLM identified {len(all_tasks)} tasks")

        # Step 3: Deduplicate by task_id
        unique_tasks = {}
        for task in all_tasks:
            tid = task.get("task_id")
            if tid:
                if tid not in unique_tasks or task.get("confidence", 0) > unique_tasks[
                    tid
                ].get("confidence", 0):
                    unique_tasks[tid] = task

        self.tasks_found = list(unique_tasks.values())
        self.discovery_count += 1
        self.last_discovery = datetime.now()

        logger.warning(
            f"[ChiefWiggumTool] Discovery #{self.discovery_count} complete. Found {len(self.tasks_found)} unique tasks"
        )

        return self.tasks_found

    # ==================== TASK PROCESSING ====================

    async def process_tasks(self):
        """Process discovered tasks"""
        logger.warning(f"[ChiefWiggumTool] Processing {len(self.tasks_found)} tasks...")

        for task in self.tasks_found:
            task_id = task.get("task_id")
            if task_id:
                logger.warning(
                    f"[ChiefWiggumTool] - {task_id}: {task.get('title', 'No title')}"
                )

    # ==================== MAIN LOOP ====================

    async def run(self):
        """Main run loop with periodic discovery"""
        self.running = True

        logger.warning("[ChiefWiggumTool] Starting...")
        logger.warning(f"[ChiefWiggumTool] Config: {self.config}")

        while self.running:
            try:
                # Discover tasks
                await self.discover_tasks()

                # Process tasks
                await self.process_tasks()

                # Wait for next cycle
                interval = self.config.get("discovery_interval", 60)
                logger.warning(f"[ChiefWiggumTool] Waiting {interval}s...")
                await asyncio.sleep(interval)

            except Exception as e:
                logger.warning(f"[ChiefWiggumTool] Error: {e}")
                traceback.print_exc()
                await asyncio.sleep(10)

    def stop(self):
        """Stop the discovery loop"""
        self.running = False
        logger.warning("[ChiefWiggumTool] Stopping...")


# ==================== TOOL REGISTRATION ====================


def get_tool_definition() -> Dict:
    """Return tool definition for tool_manager"""
    return {
        "name": "chiefwiggum",
        "description": "Task discovery subagent - queries Glain by date and uses LLM to identify tasks",
        "class": ChiefWiggumTool,
        "methods": {
            "discover": "Run task discovery once",
            "status": "Get discovery status",
            "stop": "Stop the discovery loop",
        },
    }


# ==================== ENTRY POINT ====================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ChiefWiggumTool Task Discovery")
    parser.add_argument("--config", type=str, help="Config file path")
    parser.add_argument(
        "--interval", type=int, default=60, help="Discovery interval seconds"
    )
    parser.add_argument("--days", type=int, default=14, help="Days to look back")
    parser.add_argument("--chunk", type=int, default=7, help="Date chunk size in days")
    args = parser.parse_args()

    config = {
        "discovery_interval": args.interval,
        "days_back": args.days,
        "date_chunk_days": args.chunk,
    }

    chief = ChiefWiggumTool(config)
    asyncio.run(chief.run())
