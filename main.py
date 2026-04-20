"""
REPL with HITL interrupt/resume loop for the multi-agent research system.
"""
import uuid
from langgraph.types import Command

from supervisor import build_supervisor


def _stream_supervisor(supervisor, messages, config):
    """Stream supervisor events, return (final_answer, interrupted_state)."""
    final_answer = None
    interrupted_payload = None

    for event in supervisor.stream(
        {"messages": messages},
        config=config,
        stream_mode="values",
    ):
        msgs = event.get("messages", [])
        if msgs:
            last = msgs[-1]
            role = getattr(last, "type", "")
            if role == "ai" and hasattr(last, "content") and last.content:
                final_answer = last.content

    # Check if graph is interrupted
    state = supervisor.get_state(config)
    if state.next:
        # Graph is paused at an interrupt
        interrupted_payload = None
        for task in state.tasks:
            if hasattr(task, "interrupts") and task.interrupts:
                interrupted_payload = task.interrupts[0].value
                break

    return final_answer, interrupted_payload


def _resume_stream(supervisor, command, config):
    """Resume after interrupt, return (final_answer, next_interrupted_payload)."""
    final_answer = None

    for event in supervisor.stream(
        command,
        config=config,
        stream_mode="values",
    ):
        msgs = event.get("messages", [])
        if msgs:
            last = msgs[-1]
            if hasattr(last, "type") and last.type == "ai" and last.content:
                final_answer = last.content

    state = supervisor.get_state(config)
    interrupted_payload = None
    if state.next:
        for task in state.tasks:
            if hasattr(task, "interrupts") and task.interrupts:
                interrupted_payload = task.interrupts[0].value
                break

    return final_answer, interrupted_payload


def handle_hitl(supervisor, payload, config):
    """Handle the HITL approval loop. Returns final answer string."""
    while payload is not None:
        filename = payload.get("filename", "report.md")
        preview = payload.get("content_preview", "")
        full_content = payload.get("full_content", "")

        print("\n" + "=" * 60)
        print("⏸️  ACTION REQUIRES APPROVAL")
        print("=" * 60)
        print(f"  Tool:  save_report")
        print(f"  File:  {filename}")
        print(f"\n--- Report Preview ---")
        print(preview)
        print("----------------------")

        while True:
            try:
                action = input("\n👉 approve / edit / reject: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                action = "reject"

            if action == "approve":
                cmd = Command(resume={"action": "approve"})
                final, payload = _resume_stream(supervisor, cmd, config)
                return final

            elif action == "edit":
                try:
                    feedback = input("✏️  Your feedback: ").strip()
                except (EOFError, KeyboardInterrupt):
                    feedback = ""
                cmd = Command(resume={"action": "edit", "feedback": feedback})
                final, payload = _resume_stream(supervisor, cmd, config)
                if payload is not None:
                    # Another interrupt (supervisor revised and called save_report again)
                    break  # re-enter outer while loop
                return final

            elif action == "reject":
                cmd = Command(resume={"action": "reject", "reason": "User rejected"})
                final, payload = _resume_stream(supervisor, cmd, config)
                return final

            else:
                print("  Please enter 'approve', 'edit', or 'reject'.")

    return None


def main():
    print("🤖 Multi-Agent Research System (type 'exit' to quit)")
    print("-" * 60)

    supervisor = build_supervisor()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit"):
            print("Goodbye!")
            break

        # New conversation thread per request
        thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": thread_id}}

        try:
            messages = [{"role": "user", "content": user_input}]
            final_answer, interrupted_payload = _stream_supervisor(supervisor, messages, config)

            if interrupted_payload is not None:
                final_answer = handle_hitl(supervisor, interrupted_payload, config)

            if final_answer:
                print(f"\nAgent: {final_answer}")

        except Exception as e:
            print(f"\n[ERROR] {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
