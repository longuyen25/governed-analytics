"""Lets the evaluation reach Claude through a signed-in Claude Code instead of an API key.

It stands in for anthropic.Anthropic() and takes the same calls from ClaudePlanner, so the
instructions, permissions and number checker are the ones the app uses. One difference: Claude
Code has no custom tools in this mode, so the tool choice is returned as JSON with the same fields.
"""
import json
import subprocess
import tempfile
from types import SimpleNamespace as Obj

from app.planners.base import PlannerError


class ClaudeCodeClient:
    def __init__(self):
        self.beta = Obj(messages=Obj(create=self.create))
        self.models = set()

    def create(self, *, model, messages, system, tools, output_config, **_):
        choosing = len(messages) == 1
        if choosing:
            system += "\n\nTools:\n" + json.dumps([{k: t[k] for k in ("name", "description", "input_schema")} for t in tools])
            system += "\n\nReturn the one tool to call and its input. Do not answer in text yet."
            prompt = messages[0]["content"]
            schema = {"type": "object", "additionalProperties": False, "required": ["tool", "input"], "properties": {
                "tool": {"type": "string", "enum": [t["name"] for t in tools]},
                "input": {"anyOf": [t["input_schema"] for t in tools]}}}
            extra = ["--json-schema", json.dumps(schema)]
        else:
            call, result = messages[1]["content"][0], messages[2]["content"][0]
            prompt = (f"Question: {messages[0]['content']}\n\nYou called {call.name} with {json.dumps(call.input)}.\n\n"
                      f"The tool returned:\n{result['content']}\n\nNow reply to the person.")
            extra = []
        command = ["claude", "-p", "--model", model, "--effort", output_config["effort"], "--system-prompt", system,
                   "--setting-sources", "", "--strict-mcp-config", "--tools", "", "--disable-slash-commands",
                   "--no-session-persistence", "--max-budget-usd", "1", "--output-format", "json", *extra]
        with tempfile.TemporaryDirectory() as empty:  # no project files in reach
            try:
                done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=120, cwd=empty)
                reply = json.loads(done.stdout)
            except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
                raise PlannerError("Claude Code did not return an answer.") from e
        if reply.get("is_error"):
            raise PlannerError(f"Claude Code returned an error: {str(reply.get('result'))[:120]}")
        self.models.update(reply["modelUsage"])
        if choosing:
            chosen = reply["structured_output"]
            tool = next(t for t in tools if t["name"] == chosen["tool"])
            missing = set(tool["input_schema"]["required"]) - set(chosen["input"])
            if missing:
                raise PlannerError(f"Claude chose {tool['name']} without {sorted(missing)}.")
            content, stop = [Obj(type="tool_use", id="call_1", name=chosen["tool"], input=chosen["input"])], "tool_use"
        else:
            content, stop = [Obj(type="text", text=reply["result"])], "end_turn"
        used = reply["modelUsage"].values()
        return Obj(content=content, stop_reason=stop, usage=Obj(
            input_tokens=sum(u["inputTokens"] + u["cacheReadInputTokens"] + u["cacheCreationInputTokens"] for u in used),
            output_tokens=sum(u["outputTokens"] for u in used)))
