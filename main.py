#!/usr/bin/env python3
"""
Victor - Main Entry Point
Run this file to start VICTOR.

Usage:
    python main.py              # Start with GUI Orb
    python main.py --cli        # Start in CLI mode
"""
import os
import sys
import argparse
import tempfile
import time

try:
    import msvcrt
except ImportError:
    msvcrt = None

try:
    import fcntl
except ImportError:
    fcntl = None

# Ensure project/bundle roots are first in sys.path across source and frozen builds
IS_FROZEN = getattr(sys, "frozen", False)
PROJECT_ROOT = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
BUNDLE_ROOT = getattr(sys, "_MEIPASS", PROJECT_ROOT) if IS_FROZEN else PROJECT_ROOT
for _p in (PROJECT_ROOT, BUNDLE_ROOT):
    if _p and _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
except ImportError:
    pass

class TeeLogger(object):
    def __init__(self, *streams):
        self.streams = [s for s in streams if s is not None]
    def write(self, data):
        for s in self.streams:
            try:
                s.write(data)
                s.flush()
            except Exception:
                pass
    def writelines(self, datas):
        for s in self.streams:
            try:
                s.writelines(datas)
                s.flush()
            except Exception:
                pass
    def flush(self):
        for s in self.streams:
            try:
                s.flush()
            except Exception:
                pass
    def __getattr__(self, attr):
        if self.streams:
            return getattr(self.streams[0], attr)
        return None

log_path = os.path.join(PROJECT_ROOT, "victor_error.log")
try:
    # Use append mode so we keep execution history
    log_file = open(log_path, "a", encoding="utf-8")
    sys.stdout = TeeLogger(sys.__stdout__, log_file)
    sys.stderr = TeeLogger(sys.__stderr__, log_file)
    print(f"\n==================================================")
    print(f"   VICTOR Session: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"==================================================")
except Exception:
    pass

def attach_to_default_desktop():
    """Attaches current thread to the interactive 'Default' desktop on WinSta0 so GUI and screen capture are always live."""
    try:
        import ctypes
        # Set Windows process DPI awareness to guarantee 1:1 physical pixel alignment
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

        user32 = ctypes.windll.user32
        GENERIC_ALL = 0x10000000
        hdesk = user32.OpenDesktopW("Default", 0, False, GENERIC_ALL)
        if hdesk:
            user32.SetThreadDesktop(hdesk)
            return hdesk
    except Exception:
        pass
    return None

attach_to_default_desktop()

# Single-instance kernel lock
_lock_file_handle = None

def acquire_instance_lock():
    """Acquires an exclusive OS-level kernel file lock without truncating an active PID."""
    global _lock_file_handle
    lock_path = os.path.join(tempfile.gettempdir(), "victor_prime.lock")
    try:
        fh = open(lock_path, "a+")
        if msvcrt:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        elif fcntl:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        _lock_file_handle = fh
        return True
    except (IOError, OSError):
        try:
            fh.close()
        except Exception:
            pass
        return False

def release_instance_lock():
    """Releases the OS-level lock on exit."""
    global _lock_file_handle
    if _lock_file_handle:
        try:
            if msvcrt:
                _lock_file_handle.seek(0)
                msvcrt.locking(_lock_file_handle.fileno(), msvcrt.LK_UNLCK, 1)
            elif fcntl:
                fcntl.flock(_lock_file_handle.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            _lock_file_handle.close()
        except Exception:
            pass
        _lock_file_handle = None


def run_gui(provider: str = "gemini", initial_mode: str = "compact"):
    """Run with PySide6 GUI."""
    if sys.platform.startswith("linux"):
        if "DISPLAY" not in os.environ:
            os.environ["DISPLAY"] = ":0"
        if "QT_QPA_PLATFORM" not in os.environ:
            os.environ["QT_QPA_PLATFORM"] = "xcb;wayland"
    from interface.main_window import main
    main(provider=provider, initial_mode=initial_mode)


def run_cli(provider: str = "gemini"):
    """Run in command-line mode based on resolved provider tier."""
    import asyncio

    if provider == "openai":
        from core.openai_agent import VictorOpenAIAgent
        agent = VictorOpenAIAgent()
        asyncio.run(agent.run())
    elif provider == "ollama":
        from core.ollama_agent import VictorOllamaAgent
        agent = VictorOllamaAgent()
        model = agent.resolve_model()
        if not model:
            print("[Victor] No running or installed Ollama models detected.")
            return
        print(f"\n[Victor] Local Ollama CLI ready ({model}). Type 'exit' to quit.\n")
        while True:
            try:
                user_msg = input("[You] > ").strip()
                if not user_msg:
                    continue
                if user_msg.lower() in {"exit", "quit"}:
                    break
                res = agent.run_agentic_chat(user_msg)
                print(f"\n[VICTOR]: {res.get('reply', '')}\n")
            except (KeyboardInterrupt, EOFError):
                break
    else:
        # Default: Gemini Live API
        from core.gemini_live import VictorLiveAgent
        print("\n" + "="*60)
        print("   VICTOR Live - Powered by Gemini Live API (Tier 1)")
        print("   Press Ctrl+C to quit")
        print("="*60 + "\n")

        agent = VictorLiveAgent()
        try:
            asyncio.run(agent.run())
        except KeyboardInterrupt:
            print("\n\nShutting down...")
            if hasattr(agent, "stop"):
                agent.stop()
            else:
                agent.is_running = False
                agent.stop_audio()


def run_headless():
    """Run Victor's Autonomous Free-Will Daemon without requiring display/audio GUI (ideal for servers & Android Termux)."""
    from core.autonomous_sentinel import AutonomousSentinel
    from core.autonomous_will import AutonomousWillEngine
    from core.mcp_hub import MCPHub

    print("\n" + "=" * 60)
    print("   VICTOR Headless Autonomous Organism Engine")
    print("   Press Ctrl+C to stop")
    print("=" * 60 + "\n")

    hub = MCPHub()
    print(f"[MCPHub] Initialized {hub.get_summary().get('active_servers', 0)} active MCP servers.")
    will = AutonomousWillEngine()
    initial_cycle = will.run_daily_cycle()
    print(f"[AutonomousWill] Initial cycle: {initial_cycle.get('tasks_executed', 0)} tasks executed.")

    sentinel = AutonomousSentinel()
    sentinel.start()
    try:
        while True:
            time.sleep(5)
    except KeyboardInterrupt:
        print("\n[Victor] Stopping headless autonomous engine...")
        sentinel.stop()


def run_mcp_server(server_name: str):
    """Run one of Victor's built-in stdio MCP servers directly."""
    if server_name == "pc-manager":
        from core.mcp_servers.pc_manager_server import run_standalone
        run_standalone()
    elif server_name == "security-posture":
        from core.mcp_servers.security_posture_server import run_standalone
        run_standalone()
    elif server_name == "business-automation":
        from core.mcp_servers.business_automation_server import run_standalone
        run_standalone()


def main():
    parser = argparse.ArgumentParser(description="Victor - Sovereign Autonomous AI Powerhouse")
    parser.add_argument('--cli', action='store_true', help='Run in CLI mode')
    parser.add_argument('--headless', action='store_true', help='Run headless autonomous free-will daemon')
    parser.add_argument(
        '--mcp-server',
        choices=['pc-manager', 'security-posture', 'business-automation'],
        default='',
        help='Run Victor as a standalone stdio MCP server',
    )
    parser.add_argument('--compact', action='store_true', help='Start in compact orb mode')
    parser.add_argument('--cockpit', '--maximized', action='store_true', dest='cockpit', help='Start directly in full Cockpit HUD mode')
    parser.add_argument('--provider', choices=['gemini', 'openai', 'ollama'], default='', help='Force specific provider (auto-detects Gemini -> OpenAI -> Ollama by default)')
    parser.add_argument('--pair', action='store_true', help='Show/regenerate Mobile <-> PC pairing security code and LAN URL')
    parser.add_argument('--link-port', type=int, default=8775, help='Port for Mobile <-> PC bidirectional relay')
    args = parser.parse_args()

    if args.pair:
        from core.mobile_pc_link import VictorMobilePcLinkState, _get_lan_ips
        st = VictorMobilePcLinkState()
        code = st.pairing_code
        ips = _get_lan_ips()
        print("\n=== VICTOR Mobile <-> PC Secure Pairing ===")
        for ip in ips:
            print(f"  PC Link URL : http://{ip}:{args.link_port}")
        print(f"  Security Code: {code}")
        print(f"  Paired Devices: {len(st.devices)}")
        print("Enter this PC URL + 6-digit Security Code in VICTOR Android -> SYSTEM / KEYS -> Pair with PC.\n")
        return

    if args.mcp_server:
        run_mcp_server(args.mcp_server)
        return

    if args.headless:
        run_headless()
        return

    from core.provider_manager import get_active_provider, get_provider_status
    provider = args.provider or get_active_provider()
    status = get_provider_status()
    initial_mode = "maximized" if args.cockpit else ("compact" if args.compact else "maximized")

    has_any_provider = (
        status["tier1_gemini"]["configured"]
        or status["tier2_openai"]["configured"]
        or status["tier3_ollama"]["configured"]
    )
    if not has_any_provider:
        if args.cli:
            print("[Victor] No Gemini/OpenAI API key or running Ollama model found. Please configure .env or start Ollama.")
            sys.exit(0)
        from interface.api_setup import get_api_key
        new_key = get_api_key()
        if new_key:
            env_path = os.path.join(PROJECT_ROOT, ".env")
            with open(env_path, "a", encoding="utf-8") as f:
                f.write(f'\nGEMINI_API_KEY="{new_key}"\n')
            if os.name != "nt":
                try:
                    os.chmod(env_path, 0o600)
                except OSError:
                    pass
            os.environ["GEMINI_API_KEY"] = new_key
            provider = "gemini"
        else:
            print("[Victor] No Gemini/OpenAI API key or running Ollama model found. Please configure .env or start Ollama.")
            sys.exit(0)

    if args.provider:
        explicit_status = {
            "gemini": status["tier1_gemini"]["configured"],
            "openai": status["tier2_openai"]["configured"],
            "ollama": status["tier3_ollama"]["configured"],
        }
        if not explicit_status.get(args.provider, False):
            print(f"[Victor] Requested provider '{args.provider}' is not configured or reachable.")
            return

    # Check kernel lock to guarantee strictly one instance
    if not acquire_instance_lock():
        if not args.cli:
            try:
                from PySide6.QtNetwork import QLocalSocket
                from PySide6.QtCore import QCoreApplication
                temp_app = QCoreApplication.instance() or QCoreApplication(sys.argv)
                socket = QLocalSocket()
                socket.connectToServer("victor_summon_pipe")
                if socket.waitForConnected(300):
                    socket.write(b"summon\n")
                    socket.waitForBytesWritten(300)
                    socket.disconnectFromServer()
                    print("[Victor] Summoned existing running GUI instance.")
                    return
            except Exception:
                pass
        print("[Victor] Another instance is already running. Exiting.")
        return

    import atexit
    atexit.register(release_instance_lock)

    # Start persistent Mobile <-> PC Bidirectional Link Server cleanly in background
    pc_link = None
    try:
        from core.mobile_pc_link import VictorMobilePcLinkServer, _get_lan_ips
        pc_link = VictorMobilePcLinkServer(port=args.link_port)
        pc_link.start()
        ips = _get_lan_ips()
        print(f"[VictorLink] Mobile <-> PC Relay active on http://{ips[0]}:{args.link_port} | Pairing Code: {pc_link.state.pairing_code}")
    except Exception as link_exc:
        print(f"[VictorLink] Notice: {link_exc}")

    try:
        if args.cli:
            run_cli(provider=provider)
        else:
            try:
                run_gui(provider=provider, initial_mode=initial_mode)
            except Exception as e:
                print(f"GUI not available: {e}")
                print("Falling back to CLI mode...")
                run_cli(provider=provider)
    finally:
        if pc_link:
            pc_link.stop()
        release_instance_lock()


if __name__ == "__main__":
    main()
