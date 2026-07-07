import asyncio

from mini_coagent.tools import ToolCall, register_default_tools
from mini_coagent.workspace import Workspace


def test_kv_put_undo_restores_value_with_new_version():
    async def scenario():
        workspace = Workspace(initial_kv={"price": 100})
        registry = register_default_tools()
        call = ToolCall(
            call_id="c1",
            agent_id="A",
            logical_order=1,
            tool_name="kv_put",
            args={"key": "price", "value": 120},
        )
        result = await registry.execute(call, workspace)
        value, version_after_write = await workspace.kv_get("price")
        assert value == 120

        undo = await registry.undo(result, workspace)
        restored, version_after_undo = await workspace.kv_get("price")
        assert undo.status == "ok"
        assert restored == 100
        assert version_after_undo > version_after_write

    asyncio.run(scenario())


def test_append_file_undo_restores_content():
    async def scenario():
        workspace = Workspace(initial_files={"README.md": "hello"})
        registry = register_default_tools()
        call = ToolCall(
            call_id="c1",
            agent_id="A",
            logical_order=1,
            tool_name="append_file",
            args={"path": "README.md", "text": " world"},
        )
        result = await registry.execute(call, workspace)
        content, _ = await workspace.file_read("README.md")
        assert content == "hello world"

        undo = await registry.undo(result, workspace)
        restored, _ = await workspace.file_read("README.md")
        assert undo.status == "ok"
        assert restored == "hello"

    asyncio.run(scenario())
