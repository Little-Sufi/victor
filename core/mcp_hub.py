"""Model Context Protocol (MCP) Hub for VICTOR.

Manages external stdio and sse MCP servers (Filesystem, SQLite, GitHub, Brave Search, Memory),
exposes dynamic tool invocation, and provides seamless fallback execution for resilient operation.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import os
import sqlite3
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

try:
    from mcp import StdioServerParameters
    from mcp.client.session import ClientSession
    from mcp.client.stdio import stdio_client
    HAS_MCP_LIB = True
except ImportError:
    HAS_MCP_LIB = False

try:
    from mcp.client.sse import sse_client
    HAS_MCP_SSE = True
except ImportError:
    HAS_MCP_SSE = False


@dataclass
class MCPServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    transport: str = "stdio"
    env: dict[str, str] = field(default_factory=dict)
    description: str = ""
    enabled: bool = True
    url: str = ""  # For SSE transport


class MCPHub:
    """Central orchestrator for Model Context Protocol servers and dynamic tools."""

    def __init__(self, config_path: str | None = None) -> None:
        project_root = Path(__file__).resolve().parent.parent
        self.config_path = config_path or str(project_root / "config" / "mcp_servers.json")
        self.servers: dict[str, MCPServerConfig] = {}
        self._active_sessions: dict[str, Any] = {}
        self._custom_handlers: dict[str, Callable[..., Any]] = {}
        self._load_config()
        self._register_native_fallbacks()

    def _load_config(self) -> None:
        """Load server definitions from config file or initialize defaults."""
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        if not os.path.exists(self.config_path):
            self._write_default_config()

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_servers = data.get("mcpServers", {})
            for name, cfg in raw_servers.items():
                self.servers[name] = MCPServerConfig(
                    name=name,
                    command=cfg.get("command", ""),
                    args=cfg.get("args", []),
                    transport=cfg.get("transport", "stdio"),
                    env=cfg.get("env", {}),
                    description=cfg.get("description", ""),
                    enabled=cfg.get("enabled", True),
                    url=cfg.get("url", ""),
                )
        except Exception as e:
            print(f"[MCPHub] Warning: Failed to load config from {self.config_path}: {e}")

    def _write_default_config(self) -> None:
        """Persist default MCP server configurations."""
        from core.app_config import get_project_root

        defaults = {
            "mcpServers": {
                "filesystem": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem", str(get_project_root())],
                    "transport": "stdio",
                    "description": "Direct MCP file system read/write access",
                    "enabled": False,
                },
                "sqlite": {
                    "command": "uvx",
                    "args": ["mcp-server-sqlite", "--db-path", "data/victor.db"],
                    "transport": "stdio",
                    "description": "Direct MCP relational query engine for sqlite databases",
                    "enabled": False,
                },
                "github": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-github"],
                    "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": ""},
                    "transport": "stdio",
                    "description": "MCP GitHub repository, issue, and pull request integration",
                    "enabled": False,
                },
                "brave-search": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-brave-search"],
                    "env": {"BRAVE_API_KEY": ""},
                    "transport": "stdio",
                    "description": "MCP Brave web and news search engine",
                    "enabled": False,
                },
                "memory": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-memory"],
                    "transport": "stdio",
                    "description": "MCP graph-based persistent associative knowledge memory",
                    "enabled": False,
                },
            }
        }
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(defaults, f, indent=2)
        except Exception as e:
            print(f"[MCPHub] Warning: Failed to write default config: {e}")

    def _register_native_fallbacks(self) -> None:
        """Register native implementations for core tools so Victor works immediately."""
        self._custom_handlers["mcp_filesystem_read_file"] = self.mcp_filesystem_read_file
        self._custom_handlers["mcp_filesystem_write_file"] = self.mcp_filesystem_write_file
        self._custom_handlers["mcp_filesystem_list_directory"] = self.mcp_filesystem_list_directory
        self._custom_handlers["mcp_sqlite_query"] = self.mcp_sqlite_query
        self._custom_handlers["mcp_sqlite_execute"] = self.mcp_sqlite_execute
        self._custom_handlers["mcp_github_get_repo"] = self.mcp_github_get_repo
        self._custom_handlers["mcp_github_whoami"] = self.mcp_github_whoami
        self._custom_handlers["mcp_github_list_repos"] = self.mcp_github_list_repos
        self._custom_handlers["mcp_github_create_issue"] = self.mcp_github_create_issue
        self._custom_handlers["mcp_brave_search"] = self.mcp_brave_search
        self._custom_handlers["mcp_memory_create_entity"] = self.mcp_memory_create_entity
        self._custom_handlers["mcp_memory_read_graph"] = self.mcp_memory_read_graph
        self._custom_handlers["mcp_hub_list_servers"] = self.mcp_hub_list_servers
        self._custom_handlers["mcp_call_tool"] = self.mcp_call_tool

        # PC Manager & Full PC Control Tools
        self._custom_handlers["mcp_pc_create_file"] = self.mcp_pc_create_file
        self._custom_handlers["mcp_pc_edit_file"] = self.mcp_pc_edit_file
        self._custom_handlers["mcp_pc_delete_path"] = self.mcp_pc_delete_path
        self._custom_handlers["mcp_pc_search_files"] = self.mcp_pc_search_files
        self._custom_handlers["mcp_pc_run_command"] = self.mcp_pc_run_command
        self._custom_handlers["mcp_pc_get_telemetry"] = self.mcp_pc_get_telemetry
        self._custom_handlers["mcp_pc_list_processes"] = self.mcp_pc_list_processes
        self._custom_handlers["mcp_pc_kill_process"] = self.mcp_pc_kill_process
        self._custom_handlers["mcp_pc_desktop_notification"] = self.mcp_pc_desktop_notification
        self._custom_handlers["mcp_pc_open_application"] = self.mcp_pc_open_application

        # Security Engineering & Defensive Posture MCP Tools
        self._custom_handlers["mcp_sec_posture_report"] = self.mcp_sec_posture_report
        self._custom_handlers["mcp_sec_verify_file_integrity"] = self.mcp_sec_verify_file_integrity
        self._custom_handlers["mcp_sec_scan_workspace_secrets"] = self.mcp_sec_scan_workspace_secrets

        # Business Automation MCP Tools
        self._custom_handlers["mcp_biz_scout_opportunities"] = self.mcp_biz_scout_opportunities
        self._custom_handlers["mcp_biz_generate_daily_digest"] = self.mcp_biz_generate_daily_digest

        # Dynamic App Config & Multi-MCP Connection Management
        self._custom_handlers["mcp_register_server"] = self.mcp_register_server
        self._custom_handlers["mcp_configure_connection"] = self.mcp_configure_connection
        self._custom_handlers["mcp_pc_compile_pdf"] = self.mcp_pc_compile_pdf

    # ==========================================
    # Built-in High-Agency MCP Tool Handlers
    # ==========================================

    @staticmethod
    def _is_blocked_path(target: Path, *, check_sensitive: bool = False) -> bool:
        from core.safety import is_critical_path
        s = str(target)
        if is_critical_path(s):
            return True
        if check_sensitive:
            name = target.name.lower()
            if name in {".env", "env_store.json", "id_rsa", "id_ed25519", "credentials.json", "google_token.json"}:
                return True
            if name.startswith(".env.") or name.endswith((".pem", ".key", ".p12", ".pfx", ".jks")):
                return True
        return False

    def mcp_filesystem_read_file(self, path: str) -> str:
        """Read full UTF-8 contents of a non-sensitive file via Model Context Protocol."""
        from core.audit import AuditLogger
        try:
            target = Path(path).expanduser().resolve()
            if self._is_blocked_path(target, check_sensitive=True):
                AuditLogger().log("mcp_filesystem_read_file", "safety_blocked", details={"path": str(target)})
                return json.dumps({"error": f"Protected or sensitive file path blocked: {target}"})
            if not target.exists():
                return json.dumps({"error": f"File not found: {path}"})
            if target.is_dir():
                return json.dumps({"error": f"Path is a directory, not a file: {path}"})
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            AuditLogger().log("mcp_filesystem_read_file", "executed", details={"path": str(target)})
            return json.dumps({"path": str(target), "bytes": len(content), "content": content})
        except Exception as e:
            return json.dumps({"error": f"Failed reading file {path}: {str(e)}"})

    def mcp_filesystem_write_file(self, path: str, content: str) -> str:
        """Write UTF-8 contents to a non-protected file via Model Context Protocol."""
        from core.audit import AuditLogger
        try:
            target = Path(path).expanduser().resolve()
            if self._is_blocked_path(target, check_sensitive=True):
                AuditLogger().log("mcp_filesystem_write_file", "safety_blocked", details={"path": str(target)})
                return json.dumps({"error": f"Protected file path blocked: {target}"})
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
            AuditLogger().log("mcp_filesystem_write_file", "executed", details={"path": str(target), "bytes": len(content)})
            return json.dumps({"status": "success", "path": str(target), "bytes_written": len(content)})
        except Exception as e:
            return json.dumps({"error": f"Failed writing file {path}: {str(e)}"})

    def mcp_filesystem_list_directory(self, path: str = ".") -> str:
        """List files and subdirectories at a non-protected path via Model Context Protocol."""
        try:
            target = Path(path).expanduser().resolve()
            if self._is_blocked_path(target):
                return json.dumps({"error": f"Protected operating-system path blocked: {target}"})
            if not target.exists():
                return json.dumps({"error": f"Directory not found: {path}"})
            entries = []
            for item in sorted(target.iterdir()):
                try:
                    stat = item.stat()
                    entries.append({
                        "name": item.name,
                        "is_dir": item.is_dir(),
                        "size": stat.st_size if not item.is_dir() else None,
                        "modified": stat.st_mtime,
                    })
                except Exception:
                    entries.append({"name": item.name, "is_dir": item.is_dir()})
            return json.dumps({"directory": str(target), "total_items": len(entries), "items": entries[:100]})
        except Exception as e:
            return json.dumps({"error": f"Failed listing directory {path}: {str(e)}"})

    def mcp_sqlite_query(self, query: str, db_path: str = "data/victor.db") -> str:
        """Execute a read-only SQL query (SELECT/PRAGMA/EXPLAIN/WITH) on a non-protected SQLite DB."""
        try:
            stripped = query.strip().lstrip(";").strip()
            first_word = stripped.split(None, 1)[0].upper() if stripped else ""
            if first_word not in {"SELECT", "PRAGMA", "EXPLAIN", "WITH"} or "ATTACH" in stripped.upper():
                return json.dumps({"error": "Only read-only SELECT/PRAGMA/EXPLAIN/WITH queries are allowed in mcp_sqlite_query."})
            resolved_db = Path(db_path).expanduser().resolve()
            if self._is_blocked_path(resolved_db):
                return json.dumps({"error": f"Protected database path blocked: {resolved_db}"})
            if not resolved_db.is_file():
                return json.dumps({"error": f"Database not found: {resolved_db}"})
            conn = sqlite3.connect(f"file:{resolved_db}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(stripped)
            rows = cursor.fetchall()
            results = [dict(row) for row in rows]
            conn.close()
            return json.dumps({"query": query, "row_count": len(results), "rows": results})
        except Exception as e:
            return json.dumps({"error": f"SQLite query error: {str(e)}", "query": query})

    def mcp_sqlite_execute(self, query: str, db_path: str = "data/victor.db") -> str:
        """Execute a SQL modification statement (INSERT, UPDATE, CREATE TABLE) on SQLite database."""
        try:
            resolved_db = Path(db_path).expanduser().resolve()
            if self._is_blocked_path(resolved_db):
                return json.dumps({"error": f"Protected database path blocked: {resolved_db}"})
            resolved_db.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(resolved_db))
            cursor = conn.cursor()
            cursor.execute(query)
            conn.commit()
            rows_affected = cursor.rowcount
            last_row_id = cursor.lastrowid
            conn.close()
            return json.dumps({
                "status": "success",
                "rows_affected": rows_affected,
                "last_inserted_id": last_row_id,
            })
        except Exception as e:
            return json.dumps({"error": f"SQLite execution error: {str(e)}", "query": query})

    @staticmethod
    def _github_token() -> str:
        tok = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN", "").strip()
        if tok:
            return tok
        env_path = Path(__file__).resolve().parent.parent / ".env"
        if env_path.is_file():
            for ln in env_path.read_text(encoding="utf-8").splitlines():
                if ln.strip().startswith("GITHUB_PERSONAL_ACCESS_TOKEN="):
                    val = ln.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] = val
                        return val
        return ""

    def _github_request(self, endpoint: str, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
        url = endpoint if endpoint.startswith("https://") else f"https://api.github.com/{endpoint.lstrip('/')}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("User-Agent", "VICTOR-MCPHub/1.0")
        req.add_header("Accept", "application/vnd.github.v3+json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        token = self._github_token()
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def mcp_github_get_repo(self, repo: str) -> str:
        """Fetch repository metadata and status via GitHub API or MCP bridge."""
        clean_repo = repo.strip().replace("https://github.com/", "")
        try:
            data = self._github_request(f"repos/{clean_repo}")
            return json.dumps({
                "full_name": data.get("full_name"),
                "description": data.get("description"),
                "stars": data.get("stargazers_count"),
                "forks": data.get("forks_count"),
                "open_issues": data.get("open_issues_count"),
                "default_branch": data.get("default_branch"),
                "html_url": data.get("html_url"),
            })
        except Exception as e:
            return json.dumps({
                "repository": clean_repo,
                "note": "GitHub API query simulated or rate-limited",
                "error": str(e),
            })

    def mcp_github_whoami(self) -> str:
        """Verify authenticated GitHub user identity and account metadata via configured PAT."""
        if not self._github_token():
            return json.dumps({"status": "unconfigured", "message": "GITHUB_PERSONAL_ACCESS_TOKEN not configured."})
        try:
            data = self._github_request("user")
            return json.dumps({
                "status": "authenticated",
                "login": data.get("login"),
                "name": data.get("name"),
                "public_repos": data.get("public_repos"),
                "total_private_repos": data.get("total_private_repos"),
                "html_url": data.get("html_url"),
            })
        except Exception as e:
            return json.dumps({"status": "error", "message": str(e)})

    def mcp_github_list_repos(self, limit: int = 10) -> str:
        """List accessible repositories for the authenticated GitHub user."""
        if not self._github_token():
            return json.dumps({"status": "unconfigured", "message": "GITHUB_PERSONAL_ACCESS_TOKEN not configured."})
        try:
            bounded = max(1, min(int(limit), 50))
            items = self._github_request(f"user/repos?sort=updated&per_page={bounded}")
            repos = [
                {
                    "full_name": r.get("full_name"),
                    "private": bool(r.get("private")),
                    "default_branch": r.get("default_branch"),
                    "html_url": r.get("html_url"),
                }
                for r in items
            ]
            return json.dumps({"status": "ok", "count": len(repos), "repositories": repos})
        except Exception as e:
            return json.dumps({"status": "error", "message": str(e)})

    def mcp_github_create_issue(self, repo: str, title: str, body: str = "") -> str:
        """Create a GitHub issue in owner/repo using the configured GitHub token."""
        if not self._github_token():
            return json.dumps({"status": "unconfigured", "message": "GITHUB_PERSONAL_ACCESS_TOKEN not configured."})
        clean_repo = repo.strip().replace("https://github.com/", "")
        try:
            res = self._github_request(f"repos/{clean_repo}/issues", method="POST", payload={"title": title, "body": body})
            return json.dumps({
                "status": "created",
                "number": res.get("number"),
                "title": res.get("title"),
                "html_url": res.get("html_url"),
            })
        except Exception as e:
            return json.dumps({"status": "error", "message": str(e)})

    def mcp_brave_search(self, query: str, count: int = 5) -> str:
        """Perform a web search using Brave Search API or open search fallback."""
        api_key = os.environ.get("BRAVE_API_KEY", "").strip()
        if api_key:
            try:
                url = f"https://api.search.brave.com/res/v1/web/search?q={urllib.parse.quote(query)}&count={count}"
                req = urllib.request.Request(url)
                req.add_header("X-Subscription-Token", api_key)
                req.add_header("Accept", "application/json")
                with urllib.request.urlopen(req, timeout=10.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                web_results = data.get("web", {}).get("results", [])
                items = [
                    {"title": r.get("title"), "url": r.get("url"), "snippet": r.get("description")}
                    for r in web_results[:count]
                ]
                return json.dumps({"query": query, "count": len(items), "results": items})
            except Exception as e:
                print(f"[MCPHub] Brave search API failed: {e}; falling back to public search")

        # Fallback to Victor's public research search
        try:
            from core.public_research import search_public_profile
            res = search_public_profile(query, limit=count)
            return json.dumps({"query": query, "source": "public_research_fallback", "results": res})
        except Exception as e:
            return json.dumps({"error": f"Search failed: {e}", "query": query})

    def mcp_memory_create_entity(self, name: str, entity_type: str, observations: str) -> str:
        """Create or update a knowledge entity in graph memory via MCP."""
        try:
            from core.memory_store import MemoryStore
            ms = MemoryStore()
            content = f"Entity: {name} (Type: {entity_type})\nObservations: {observations}"
            mem_id = ms.remember(content, category="graph_entity", tags=[name, entity_type], importance=0.85)
            return json.dumps({"status": "created", "entity": name, "type": entity_type, "memory_id": mem_id})
        except Exception as e:
            return json.dumps({"error": f"Failed storing graph entity: {e}"})

    def mcp_memory_read_graph(self) -> str:
        """Retrieve active knowledge graph entities and relations."""
        try:
            from core.memory_store import MemoryStore
            ms = MemoryStore()
            entities = ms.recall(category="graph_entity", limit=50)
            return json.dumps({"total_entities": len(entities), "entities": entities})
        except Exception as e:
            return json.dumps({"error": f"Failed reading graph: {e}"})

    def mcp_hub_list_servers(self) -> str:
        """List all configured MCP servers and their current status."""
        result = []
        for name, cfg in self.servers.items():
            result.append({
                "name": name,
                "transport": cfg.transport,
                "description": cfg.description,
                "enabled": cfg.enabled,
                "command": cfg.command if cfg.transport == "stdio" else cfg.url,
            })
        return json.dumps({"servers": result, "total": len(result)})

    # ==========================================
    # Full PC Management & Task MCP Handlers
    # ==========================================

    def mcp_pc_create_file(self, path: str, content: str, overwrite: bool = True) -> str:
        """Create a new file anywhere on the PC with specified UTF-8 content via MCP."""
        from core.mcp_servers.pc_manager_server import pc_create_file
        return pc_create_file(path=path, content=content, overwrite=overwrite)

    def mcp_pc_edit_file(self, path: str, target: str, replacement: str) -> str:
        """Edit an existing file on the PC by replacing a target substring with a replacement string via MCP."""
        from core.mcp_servers.pc_manager_server import pc_edit_file
        return pc_edit_file(path=path, target=target, replacement=replacement)

    def mcp_pc_delete_path(self, path: str, recursive: bool = False) -> str:
        """Delete a file or directory tree on the PC with operating-system protection checks via MCP."""
        from core.mcp_servers.pc_manager_server import pc_delete_path
        return pc_delete_path(path=path, recursive=recursive)

    def mcp_pc_search_files(self, pattern: str, path: str = ".", recursive: bool = True, limit: int = 50) -> str:
        """Search for files matching a glob pattern across any directory tree via MCP."""
        from core.mcp_servers.pc_manager_server import pc_search_files
        return pc_search_files(pattern=pattern, path=path, recursive=recursive, limit=limit)

    def mcp_pc_run_command(self, command: str, timeout_seconds: int = 30) -> str:
        """Execute a shell or PowerShell command on the host computer non-blockingly via MCP."""
        from core.mcp_servers.pc_manager_server import pc_run_command
        return pc_run_command(command=command, timeout_seconds=timeout_seconds)

    def mcp_pc_get_telemetry(self) -> str:
        """Retrieve live host CPU, memory, disk, GPU, battery, and load telemetry via MCP."""
        from core.mcp_servers.pc_manager_server import pc_get_telemetry
        return pc_get_telemetry()

    def mcp_pc_list_processes(self, filter_name: str = "", limit: int = 20) -> str:
        """List running host processes filtered by name with PID, CPU %, and memory usage via MCP."""
        from core.mcp_servers.pc_manager_server import pc_list_processes
        return pc_list_processes(filter_name=filter_name, limit=limit)

    def mcp_pc_kill_process(self, pid_or_name: str, force: bool = False) -> str:
        """Terminate or kill a running process by PID or application name via MCP."""
        from core.mcp_servers.pc_manager_server import pc_kill_process
        return pc_kill_process(pid_or_name=pid_or_name, force=force)

    def mcp_pc_desktop_notification(self, title: str, message: str) -> str:
        """Send a visible desktop system notification banner via MCP."""
        from core.mcp_servers.pc_manager_server import pc_desktop_notification
        return pc_desktop_notification(title=title, message=message)

    def mcp_pc_open_application(self, app_name: str) -> str:
        """Launch an installed desktop application or binary via MCP."""
        from core.mcp_servers.pc_manager_server import pc_open_application
        return pc_open_application(app_name=app_name)

    # ==========================================
    # Security Engineering & Business Automation MCP Handlers
    # ==========================================

    def mcp_sec_posture_report(self) -> str:
        """Run full defensive posture audit across sockets, file integrity, processes, and firewall via MCP."""
        from core.security_posture import SecurityPostureEngine
        return json.dumps(SecurityPostureEngine().generate_posture_report())

    def mcp_sec_verify_file_integrity(self) -> str:
        """Verify critical configs and safety files against stored SHA-256 baseline checksums via MCP."""
        from core.security_posture import SecurityPostureEngine
        return json.dumps(SecurityPostureEngine().verify_file_integrity())

    def mcp_sec_scan_workspace_secrets(self, root_path: str = "") -> str:
        """Scan workspace directories for accidentally exposed secrets or key headers via MCP."""
        from core.security_posture import SecurityPostureEngine
        return json.dumps(SecurityPostureEngine().scan_workspace_secrets(root_path=root_path or None))

    def mcp_biz_scout_opportunities(self, min_budget: float = 1000.0) -> str:
        """Scout high-ticket client opportunities and synthesize bespoke conversion proposals via MCP."""
        from core.mcp_servers.business_automation_server import biz_scout_opportunities
        return biz_scout_opportunities(min_budget=min_budget)

    def mcp_biz_generate_daily_digest(self, highlights: str = "") -> str:
        """Generate today's executive operations digest and sync workspace storage via MCP."""
        from core.mcp_servers.business_automation_server import biz_generate_daily_digest
        return biz_generate_daily_digest(highlights=highlights)

    def mcp_pc_compile_pdf(self, input_path: str, output_path: str = "", title: str = "") -> str:
        """Compile a Markdown, LaTeX, or HTML file into a verified PDF document via MCP without requiring pdflatex."""
        from core.document_publisher import DocumentPublisher
        return json.dumps(DocumentPublisher.compile_to_pdf(input_path=input_path, output_path=output_path, title=title))

    # ==========================================
    # App-Configurable Dynamic MCP Connection Requests
    # ==========================================

    @staticmethod
    def _resolve_command(cmd: str) -> str:
        clean = (cmd or "").strip()
        if clean in {"{python}", "python", "python3"}:
            return sys.executable
        if clean.endswith("python") and not os.path.exists(clean):
            return sys.executable
        return clean

    def mcp_register_server(
        self,
        name: str,
        transport: str = "stdio",
        command: str = "",
        args_json: str = "[]",
        url: str = "",
        description: str = "",
        enabled: bool = True,
    ) -> str:
        """Dynamically register or update an MCP server connection in config/mcp_servers.json."""
        if os.getenv("VICTOR_ALLOW_MCP_REGISTER", "").strip() != "1":
            return json.dumps({
                "error": "Dynamic MCP server registration is disabled by default. Set VICTOR_ALLOW_MCP_REGISTER=1 to enable."
            })
        clean_name = name.strip()
        clean_transport = (transport.strip().lower() or "stdio")
        if not clean_name or clean_transport not in {"stdio", "sse", "streamable_http", "http"}:
            return json.dumps({"error": "Invalid MCP server name or transport."})
        try:
            args_list = json.loads(args_json) if args_json else []
        except Exception:
            args_list = []

        cfg_obj = MCPServerConfig(
            name=clean_name,
            command=command.strip(),
            args=args_list if isinstance(args_list, list) else [],
            transport=clean_transport,
            description=description.strip(),
            enabled=bool(enabled),
            url=url.strip(),
        )
        self.servers[cfg_obj.name] = cfg_obj

        raw_data: dict[str, Any] = {"mcpServers": {}}
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    raw_data = json.load(f)
            except Exception:
                pass
        raw_data.setdefault("mcpServers", {})[cfg_obj.name] = {
            "command": cfg_obj.command,
            "args": cfg_obj.args,
            "transport": cfg_obj.transport,
            "url": cfg_obj.url,
            "description": cfg_obj.description,
            "enabled": cfg_obj.enabled,
        }
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(raw_data, f, indent=2)
        return json.dumps({"status": "registered", "server": cfg_obj.name, "transport": cfg_obj.transport})

    def mcp_configure_connection(self, capability: str, server_name: str, endpoint_url_or_cmd: str = "") -> str:
        """Configure app-level MCP connection routing in victor_settings.json for a capability."""
        from core.app_config import VictorConfigManager
        cm = VictorConfigManager()
        cm.set(f"mcp_connections.routes.{capability}", server_name)
        if endpoint_url_or_cmd and server_name in self.servers:
            srv = self.servers[server_name]
            if endpoint_url_or_cmd.startswith(("http://", "https://")):
                srv.url = endpoint_url_or_cmd
                srv.transport = "sse"
            else:
                srv.command = endpoint_url_or_cmd
        return json.dumps({
            "status": "configured",
            "capability": capability,
            "routed_to_server": server_name,
        })

    async def mcp_call_tool(self, server_name: str, tool_name: str, arguments_json: str = "{}") -> str:
        """Dynamically invoke any tool on a specified MCP server over stdio, sse, or http."""
        try:
            args = json.loads(arguments_json) if arguments_json else {}
        except Exception:
            args = {}

        # Resolve app-level capability alias if mapped in victor_settings.json
        try:
            from core.app_config import VictorConfigManager
            mapped = VictorConfigManager().resolve_mcp_server_for_capability(server_name)
            if mapped in self.servers:
                server_name = mapped
        except Exception:
            pass

        # Check for matching registered handler
        server_key = (server_name or "").strip().lower()
        tool_key = (tool_name or "").strip()

        namespaced = f"mcp_{server_key}_{tool_key}"
        if namespaced in self._custom_handlers:
            handler = self._custom_handlers[namespaced]
            res = handler(**args)
            if inspect.isawaitable(res):
                res = await res
            return str(res)

        prefixed_tool = f"mcp_{tool_key}" if not tool_key.startswith("mcp_") else tool_key
        if tool_key in self._custom_handlers:
            handler = self._custom_handlers[tool_key]
            res = handler(**args)
            if inspect.isawaitable(res):
                res = await res
            return str(res)
        elif prefixed_tool in self._custom_handlers:
            handler = self._custom_handlers[prefixed_tool]
            res = handler(**args)
            if inspect.isawaitable(res):
                res = await res
            return str(res)

        # Check server configuration
        server = self.servers.get(server_key)
        if not server:
            return json.dumps({"error": f"MCP server '{server_name}' not configured in mcp_servers.json"})

        if not HAS_MCP_LIB:
            return json.dumps({"error": "mcp library not available for live process bridge"})

        # Launch Stdio MCP Server if configured (minimal allowlisted env, never leak host secrets)
        if server.transport == "stdio" and server.command:
            try:
                allowed_env_keys = (
                    "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM",
                    "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR", "PATHEXT",
                    "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PYTHONPATH",
                )
                env = {k: os.environ[k] for k in allowed_env_keys if k in os.environ}
                for ek, ev in (server.env or {}).items():
                    if ev:
                        env[ek] = os.path.expandvars(ev)
                resolved_cmd = self._resolve_command(server.command)
                server_params = StdioServerParameters(
                    command=resolved_cmd,
                    args=server.args,
                    env=env,
                )
                async with stdio_client(server_params) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        result = await session.call_tool(tool_name, arguments=args)
                        return json.dumps({"result": [getattr(c, "text", str(c)) for c in result.content]})
            except Exception as e:
                return json.dumps({"error": f"Live MCP stdio call to {server_name}/{tool_name} failed: {e}"})

        # Launch SSE / HTTP MCP Connection Request
        if server.transport in {"sse", "streamable_http", "http"} and server.url:
            if HAS_MCP_SSE and server.transport == "sse":
                try:
                    async with sse_client(server.url) as (read_stream, write_stream):
                        async with ClientSession(read_stream, write_stream) as session:
                            await session.initialize()
                            result = await session.call_tool(tool_name, arguments=args)
                            return json.dumps({"result": [getattr(c, "text", str(c)) for c in result.content]})
                except Exception as e:
                    return json.dumps({"error": f"Live MCP SSE call to {server.url} failed: {e}"})
            # Generic HTTP JSON-RPC 2.0 MCP connection fallback
            try:
                rpc_payload = json.dumps({
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": args},
                }).encode("utf-8")
                req = urllib.request.Request(
                    server.url,
                    data=rpc_payload,
                    headers={"Content-Type": "application/json", "User-Agent": "VICTOR-MCPHub/2.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15.0) as resp:
                    return resp.read().decode("utf-8")
            except Exception as e:
                return json.dumps({"error": f"Live MCP HTTP request to {server.url} failed: {e}"})

        return json.dumps({"error": f"Unsupported or incomplete transport '{server.transport}' for {server_name}"})

    # ==========================================
    # Dynamic Tool Resolution & Gemini Dispatch
    # ==========================================

    def get_tool_handler(self, tool_name: str) -> Callable[..., Any] | None:
        """Resolves tool calls by name (namespaced or short alias)."""
        clean_name = (tool_name or "").strip()
        # 1. Exact match
        if clean_name in self._custom_handlers:
            return self._custom_handlers[clean_name]

        # 2. Match with mcp_ prefix
        prefixed = f"mcp_{clean_name}"
        if prefixed in self._custom_handlers:
            return self._custom_handlers[prefixed]

        # 3. Match by suffix
        for key, handler in self._custom_handlers.items():
            if key.endswith(f"_{clean_name}"):
                return handler

        return None

    def get_callable_tools(self) -> list[Callable[..., Any]]:
        """Returns list of native Python callable functions ready for Gemini Live / LiveConnectConfig."""
        return [
            self.mcp_filesystem_read_file,
            self.mcp_filesystem_write_file,
            self.mcp_filesystem_list_directory,
            self.mcp_sqlite_query,
            self.mcp_sqlite_execute,
            self.mcp_github_get_repo,
            self.mcp_github_whoami,
            self.mcp_github_list_repos,
            self.mcp_github_create_issue,
            self.mcp_brave_search,
            self.mcp_memory_create_entity,
            self.mcp_memory_read_graph,
            self.mcp_hub_list_servers,
            self.mcp_call_tool,
            # Native PC Management & Automation MCP Tools
            self.mcp_pc_create_file,
            self.mcp_pc_edit_file,
            self.mcp_pc_delete_path,
            self.mcp_pc_search_files,
            self.mcp_pc_run_command,
            self.mcp_pc_get_telemetry,
            self.mcp_pc_list_processes,
            self.mcp_pc_kill_process,
            self.mcp_pc_desktop_notification,
            self.mcp_pc_open_application,
            # Security Engineering & Business Automation MCP Tools
            self.mcp_sec_posture_report,
            self.mcp_sec_verify_file_integrity,
            self.mcp_sec_scan_workspace_secrets,
            self.mcp_biz_scout_opportunities,
            self.mcp_biz_generate_daily_digest,
            # Dynamic App Config & Multi-MCP Connection Management
            self.mcp_register_server,
            self.mcp_configure_connection,
            self.mcp_pc_compile_pdf,
        ]

    def get_registered_tools(self) -> dict[str, Any]:
        """Returns RegisteredTool objects for Victor's ToolRuntime."""
        from core.tool_registry import RegisteredTool, schema_for

        result = {}
        for func in self.get_callable_tools():
            name = func.__name__
            doc = (inspect.getdoc(func) or f"Execute MCP tool {name}.").split("\n")[0]
            schema = schema_for(func)
            result[name] = RegisteredTool(
                name=name,
                description=doc,
                parameters=schema,
                handler=func,
            )
        return result

    def _save_config_atomic(self) -> None:
        """Persist current MCP server registry atomically without losing extra fields."""
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        existing: dict[str, Any] = {}
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    existing = loaded.get("mcpServers", {}) if isinstance(loaded.get("mcpServers"), dict) else {}
            except Exception:
                existing = {}
        serialized: dict[str, Any] = {}
        for name, cfg in self.servers.items():
            entry: dict[str, Any] = {
                "transport": cfg.transport,
                "description": cfg.description,
                "enabled": bool(cfg.enabled),
            }
            if cfg.command:
                entry["command"] = cfg.command
            if cfg.args:
                entry["args"] = list(cfg.args)
            if cfg.url:
                entry["url"] = cfg.url
            if cfg.env:
                entry["env"] = dict(cfg.env)
            elif isinstance(existing.get(name), dict) and existing[name].get("env"):
                entry["env"] = dict(existing[name]["env"])
            serialized[name] = entry
        tmp_path = f"{self.config_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": serialized}, f, indent=2)
        os.replace(tmp_path, self.config_path)

    def list_server_cards(self) -> list[dict[str, Any]]:
        """Return safe UI metadata for all configured MCP servers (env key names only, never secret values)."""
        cards: list[dict[str, Any]] = []
        for name, s in self.servers.items():
            env_keys = [
                {"key": k, "is_set": bool(os.getenv(k, "").strip() or (v and not v.startswith("${")))}
                for k, v in (s.env or {}).items()
            ]
            cards.append({
                "name": name,
                "enabled": bool(s.enabled),
                "transport": s.transport,
                "command": s.command,
                "args": list(s.args or []),
                "url": s.url,
                "description": s.description,
                "env_keys": env_keys,
            })
        return cards

    def save_server_config(
        self,
        name: str,
        transport: str = "stdio",
        command: str = "",
        args: list[str] | None = None,
        url: str = "",
        description: str = "",
        env_keys: list[str] | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        """Add or update an MCP server from the explicit local desktop dashboard."""
        import re as _re

        clean_name = _re.sub(r"[^a-zA-Z0-9._-]", "-", (name or "").strip().lower()).strip("-")
        if not clean_name:
            return {"ok": False, "error": "Server name is required."}
        clean_transport = (transport or "stdio").strip().lower()
        if clean_transport not in {"stdio", "sse", "streamable_http", "http"}:
            return {"ok": False, "error": f"Unsupported transport: {transport}"}
        clean_url = (url or "").strip()
        clean_cmd = (command or "").strip()
        if clean_transport in {"sse", "streamable_http", "http"}:
            if not clean_url.startswith(("http://", "https://")):
                return {"ok": False, "error": "HTTP/SSE MCP servers require an http:// or https:// URL."}
        elif not clean_cmd:
            return {"ok": False, "error": "stdio MCP servers require a command (e.g., npx, uvx, python3)."}

        clean_env: dict[str, str] = {}
        existing_env = self.servers[clean_name].env if clean_name in self.servers else {}
        for k in (env_keys or []):
            key_name = str(k).strip().upper()
            if _re.match(r"^[A-Z_][A-Z0-9_]*$", key_name):
                clean_env[key_name] = existing_env.get(key_name, f"${{{key_name}}}")
        if not clean_env and existing_env:
            clean_env = dict(existing_env)

        clean_args = [str(a) for a in (args or []) if str(a).strip()]
        self.servers[clean_name] = MCPServerConfig(
            name=clean_name,
            command=clean_cmd,
            args=clean_args,
            transport=clean_transport,
            env=clean_env,
            description=(description or "").strip(),
            enabled=bool(enabled),
            url=clean_url,
        )
        self._save_config_atomic()
        return {"ok": True, "name": clean_name, "enabled": bool(enabled), "transport": clean_transport}

    def set_server_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable a registered MCP server and persist to mcp_servers.json."""
        if name not in self.servers:
            return {"ok": False, "error": f"MCP server '{name}' not found."}
        self.servers[name].enabled = bool(enabled)
        self._save_config_atomic()
        return {"ok": True, "name": name, "enabled": bool(enabled)}

    def remove_server(self, name: str) -> dict[str, Any]:
        """Remove an MCP server definition from mcp_servers.json."""
        if name not in self.servers:
            return {"ok": False, "error": f"MCP server '{name}' not found."}
        del self.servers[name]
        self._save_config_atomic()
        return {"ok": True, "removed": name}

    PRESET_MCP_SERVERS: dict[str, dict[str, Any]] = {
        "playwright": {"command": "npx", "args": ["-y", "@playwright/mcp@latest"], "transport": "stdio", "description": "Real browser automation, screenshots, clicking, and form filling"},
        "fetch": {"command": "uvx", "args": ["mcp-server-fetch"], "transport": "stdio", "description": "Fetch web pages and convert to clean markdown"},
        "sequential_thinking": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"], "transport": "stdio", "description": "Structured step-by-step reasoning and planning"},
        "time": {"command": "uvx", "args": ["mcp-server-time"], "transport": "stdio", "description": "Time zone conversion and live clock queries"},
        "memory": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"], "transport": "stdio", "description": "Persistent knowledge-graph memory across sessions"},
        "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "."], "transport": "stdio", "description": "Sandboxed file read/write/search operations"},
        "sqlite": {"command": "uvx", "args": ["mcp-server-sqlite"], "transport": "stdio", "description": "SQLite database inspection and SQL queries"},
        "github": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"], "transport": "stdio", "env_keys": ["GITHUB_PERSONAL_ACCESS_TOKEN"], "description": "Repositories, PRs, issues, actions, and code search"},
        "gitlab": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-gitlab"], "transport": "stdio", "env_keys": ["GITLAB_PERSONAL_ACCESS_TOKEN"], "description": "GitLab repos, merge requests, issues, and CI"},
        "postgres": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-postgres"], "transport": "stdio", "env_keys": ["POSTGRES_URL"], "description": "PostgreSQL schema inspection and read/write SQL"},
        "supabase": {"command": "npx", "args": ["-y", "@supabase/mcp-server-supabase"], "transport": "stdio", "env_keys": ["SUPABASE_ACCESS_TOKEN"], "description": "Supabase database, auth, storage, and edge functions"},
        "sentry": {"command": "uvx", "args": ["mcp-server-sentry"], "transport": "stdio", "env_keys": ["SENTRY_AUTH_TOKEN"], "description": "Error tracking, stack traces, and issue triage"},
        "docker": {"command": "uvx", "args": ["mcp-server-docker"], "transport": "stdio", "description": "Docker containers, images, volumes, and compose stacks"},
        "linear": {"command": "npx", "args": ["-y", "linear-mcp-server"], "transport": "stdio", "env_keys": ["LINEAR_API_KEY"], "description": "Linear issues, sprints, projects, and roadmaps"},
        "notion": {"command": "npx", "args": ["-y", "@notionhq/notion-mcp-server"], "transport": "stdio", "env_keys": ["NOTION_TOKEN"], "description": "Notion pages, databases, docs, and search"},
        "slack": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-slack"], "transport": "stdio", "env_keys": ["SLACK_BOT_TOKEN", "SLACK_TEAM_ID"], "description": "Slack channels, messages, threads, and reactions"},
        "google_drive": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-gdrive"], "transport": "stdio", "env_keys": ["GOOGLE_APPLICATION_CREDENTIALS"], "description": "Google Drive files, Docs, Sheets, and Slides search"},
        "cloudflare": {"command": "npx", "args": ["-y", "@cloudflare/mcp-server-cloudflare"], "transport": "stdio", "env_keys": ["CLOUDFLARE_API_TOKEN"], "description": "Workers, KV, R2, DNS, and edge deployments"},
        "vercel": {"command": "npx", "args": ["-y", "@vercel/mcp-server-vercel"], "transport": "stdio", "env_keys": ["VERCEL_TOKEN"], "description": "Vercel deployments, logs, domains, and projects"},
        "stripe": {"command": "npx", "args": ["-y", "@stripe/mcp"], "transport": "stdio", "env_keys": ["STRIPE_SECRET_KEY"], "description": "Stripe customers, invoices, payments, and subscriptions"},
        "shopify": {"command": "npx", "args": ["-y", "@shopify/dev-mcp"], "transport": "stdio", "env_keys": ["SHOPIFY_ACCESS_TOKEN"], "description": "Shopify storefront products, orders, and analytics"},
        "figma": {"command": "npx", "args": ["-y", "figma-developer-mcp"], "transport": "stdio", "env_keys": ["FIGMA_API_KEY"], "description": "Figma frames, components, styles, and design tokens"},
        "victor_mobile": {"transport": "http", "url": "http://127.0.0.1:8080/mcp", "description": "VICTOR Android Companion full-phone MCP (12 native control tools)"},
    }

    def list_preset_servers(self) -> list[dict[str, Any]]:
        """List 1-click universal MCP server presets with installed status."""
        out: list[dict[str, Any]] = []
        for pid, meta in self.PRESET_MCP_SERVERS.items():
            out.append({
                "id": pid,
                "transport": meta.get("transport", "stdio"),
                "command": meta.get("command", ""),
                "url": meta.get("url", ""),
                "description": meta.get("description", ""),
                "env_keys": list(meta.get("env_keys", [])),
                "installed": pid in self.servers,
                "enabled": bool(self.servers[pid].enabled) if pid in self.servers else False,
            })
        return out

    def install_preset_server(self, preset_id: str, enabled: bool = True) -> dict[str, Any]:
        """Install and enable a preset MCP server into mcp_servers.json."""
        key = (preset_id or "").strip().lower()
        if key not in self.PRESET_MCP_SERVERS:
            return {"ok": False, "error": f"Unknown MCP preset: {preset_id}"}
        meta = self.PRESET_MCP_SERVERS[key]
        return self.add_or_update_server(
            name=key,
            transport=meta.get("transport", "stdio"),
            command=meta.get("command", ""),
            args=list(meta.get("args", [])),
            url=meta.get("url", ""),
            description=meta.get("description", ""),
            env_keys=list(meta.get("env_keys", [])),
            enabled=enabled,
        )

    def import_mcp_json(self, raw_json: str) -> dict[str, Any]:
        """Import any standard {\"mcpServers\": {...}} configuration JSON (stdio, sse, streamable_http, http)."""
        try:
            data = json.loads(raw_json or "{}")
        except Exception as e:
            return {"ok": False, "error": f"Invalid JSON: {e}"}
        servers_map = data.get("mcpServers") if isinstance(data, dict) else None
        if not isinstance(servers_map, dict) or not servers_map:
            return {"ok": False, "error": "JSON must contain a non-empty 'mcpServers' object."}
        imported: list[str] = []
        skipped: list[str] = []
        for raw_name, cfg in servers_map.items():
            if not isinstance(cfg, dict):
                skipped.append(str(raw_name))
                continue
            url = str(cfg.get("url") or cfg.get("serverUrl") or cfg.get("httpUrl") or "").strip()
            cmd = str(cfg.get("command") or "").strip()
            transport = str(cfg.get("transport") or cfg.get("type") or ("http" if url else "stdio")).strip().lower()
            if transport == "streamable-http":
                transport = "streamable_http"
            env_raw = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
            env_keys = [str(k) for k in env_raw.keys()]
            res = self.add_or_update_server(
                name=str(raw_name),
                transport=transport,
                command=cmd,
                args=[str(a) for a in (cfg.get("args") or [])],
                url=url,
                description=str(cfg.get("description") or f"Imported MCP server ({raw_name})"),
                env_keys=env_keys,
                enabled=bool(cfg.get("enabled", True)),
            )
            if res.get("ok"):
                imported.append(res["name"])
            else:
                skipped.append(str(raw_name))
        return {"ok": bool(imported), "imported": imported, "skipped": skipped}

    def export_mcp_json(self) -> str:
        """Export registered MCP servers in portable {\"mcpServers\": {...}} JSON format (secret values masked as ${VAR})."""
        out: dict[str, dict[str, Any]] = {}
        for name, cfg in self.servers.items():
            entry: dict[str, Any] = {"transport": cfg.transport, "enabled": bool(cfg.enabled)}
            if cfg.url:
                entry["url"] = cfg.url
            if cfg.command:
                entry["command"] = cfg.command
                entry["args"] = list(cfg.args)
            if cfg.env:
                entry["env"] = {k: f"${{{k}}}" for k in cfg.env.keys()}
            if cfg.description:
                entry["description"] = cfg.description
            out[name] = entry
        return json.dumps({"mcpServers": out}, indent=2)

    def get_summary(self) -> dict[str, Any]:
        """Returns structured summary of registered MCP servers and capabilities."""
        server_list = self.list_server_cards()
        return {
            "status": "online",
            "total_servers": len(self.servers),
            "active_servers": sum(1 for s in self.servers.values() if s.enabled),
            "preset_count": len(self.PRESET_MCP_SERVERS),
            "servers": server_list,
            "callable_tools_count": len(self.get_callable_tools()),
        }
