"""Tiny helper library to generate n8n workflow JSON from Python.

Why generate instead of hand-editing JSON: the same GHL call patterns, gate logic and
logging appear in every workflow. Generating them keeps every workflow consistent and
lets the prompts live in /prompts as plain text.
"""
import json
import uuid

PG_CRED = {"postgres": {"id": "LCEpostgres00001", "name": "LCE Postgres"}}
ANTHROPIC_CRED = {"anthropicApi": {"id": "LCEanthropic0001", "name": "LCE Anthropic"}}
ERROR_WORKFLOW_ID = "LCE99errorHandlr"

GATE = "$('Gate').first().json"
CTX = GATE + ".ctx"


def _uid(seed):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "lce/" + seed))


class WF:
    def __init__(self, wid, name, description=""):
        self.id = wid
        self.name = name
        self.description = description
        self.nodes = []
        self.conns = {}
        self.names = set()

    # ---------- generic ----------
    def add(self, name, ntype, version, pos, params, creds=None, **extra):
        assert name not in self.names, f"duplicate node name {name}"
        self.names.add(name)
        node = {
            "parameters": params,
            "id": _uid(self.id + "/" + name),
            "name": name,
            "type": ntype,
            "typeVersion": version,
            "position": list(pos),
        }
        if creds:
            node["credentials"] = creds
        node.update(extra)
        self.nodes.append(node)
        return name

    def link(self, src, dst, out=0, inp=0):
        assert src in self.names, src
        assert dst in self.names, dst
        outs = self.conns.setdefault(src, {"main": []})["main"]
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": dst, "type": "main", "index": inp})

    def chain(self, *names):
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    # ---------- node builders ----------
    def webhook(self, name, path, pos, response="onReceived"):
        params = {"httpMethod": "POST", "path": path, "options": {}}
        if response != "onReceived":
            params["responseMode"] = response
        return self.add(name, "n8n-nodes-base.webhook", 2, pos, params, webhookId=_uid(self.id + "/wh/" + path))

    def respond(self, name, pos, body_expr, code_expr="={{ $json.status_code || 200 }}"):
        return self.add(name, "n8n-nodes-base.respondToWebhook", 1.1, pos, {
            "respondWith": "json",
            "responseBody": body_expr,
            "options": {"responseCode": code_expr},
        })

    def code(self, name, pos, js, each=False):
        params = {"jsCode": js.strip() + "\n"}
        if each:
            params["mode"] = "runOnceForEachItem"
        return self.add(name, "n8n-nodes-base.code", 2, pos, params)

    def switch(self, name, pos, expr, n):
        return self.add(name, "n8n-nodes-base.switch", 3.2, pos, {
            "mode": "expression",
            "numberOutputs": n,
            "output": expr,
        })

    def pg(self, name, pos, query, params_expr=None, **extra):
        p = {"operation": "executeQuery", "query": query.strip(), "options": {}}
        if params_expr:
            p["options"]["queryReplacement"] = params_expr
        return self.add(name, "n8n-nodes-base.postgres", 2.6, pos, p, creds=PG_CRED, **extra)

    def http(self, name, pos, method, url, headers=None, body=None, never_error=False, full=False,
             anthropic=False, timeout=30000, retry=True, **extra):
        p = {"method": method, "url": url}
        if anthropic:
            p["authentication"] = "predefinedCredentialType"
            p["nodeCredentialType"] = "anthropicApi"
        if headers:
            p["sendHeaders"] = True
            p["headerParameters"] = {"parameters": [{"name": k, "value": v} for k, v in headers]}
        if body is not None:
            p["sendBody"] = True
            p["specifyBody"] = "json"
            p["jsonBody"] = body
        opts = {"timeout": timeout}
        if never_error or full:
            opts["response"] = {"response": {}}
            if never_error:
                opts["response"]["response"]["neverError"] = True
            if full:
                opts["response"]["response"]["fullResponse"] = True
        p["options"] = opts
        if retry and not never_error:
            extra.setdefault("retryOnFail", True)
            extra.setdefault("maxTries", 3)
            extra.setdefault("waitBetweenTries", 2000)
        return self.add(name, "n8n-nodes-base.httpRequest", 4.2, pos, p,
                        creds=ANTHROPIC_CRED if anthropic else None, **extra)

    def wait(self, name, pos, amount_expr):
        return self.add(name, "n8n-nodes-base.wait", 1.1, pos, {"amount": amount_expr, "unit": "seconds"},
                        webhookId=_uid(self.id + "/wait/" + name))

    def schedule(self, name, pos, minutes):
        return self.add(name, "n8n-nodes-base.scheduleTrigger", 1.2, pos,
                        {"rule": {"interval": [{"field": "minutes", "minutesInterval": minutes}]}})

    def sticky(self, pos, content, w=420, h=260, color=None):
        n = f"Note {len([x for x in self.nodes if x['type'].endswith('stickyNote')]) + 1}"
        p = {"content": content.strip(), "height": h, "width": w}
        if color:
            p["color"] = color
        return self.add(n, "n8n-nodes-base.stickyNote", 1, pos, p)

    # ---------- GHL helpers ----------
    @staticmethod
    def ghl_headers(ctx=CTX, kind="ver"):
        return [
            ("Authorization", "=Bearer {{ " + ctx + ".token }}"),
            ("Version", "={{ " + ctx + "." + kind + " }}"),
            ("Accept", "application/json"),
        ]

    def ghl(self, name, pos, method, path_expr, body=None, kind="ver", ctx=CTX, **kw):
        """path_expr is an n8n template fragment appended to the base URL, e.g. '/contacts/{{ X.contact_id }}'"""
        url = "={{ " + ctx + ".base }}" + path_expr
        return self.http(name, pos, method, url, headers=self.ghl_headers(ctx, kind), body=body, **kw)

    def claude(self, name, pos, body_expr="={{ JSON.stringify($json.request) }}", ctx=CTX):
        return self.http(name, pos, "POST", "={{ " + ctx + ".llm_base }}/v1/messages",
                         headers=[("anthropic-version", "2023-06-01")], body=body_expr, anthropic=True,
                         timeout=90000, retryOnFail=True, maxTries=3, waitBetweenTries=5000)

    # ---------- output ----------
    def to_json(self, error_workflow=True, tags=None):
        settings = {"executionOrder": "v1", "saveManualExecutions": True, "callerPolicy": "workflowsFromSameOwner"}
        if error_workflow and self.id != ERROR_WORKFLOW_ID:
            settings["errorWorkflow"] = ERROR_WORKFLOW_ID
        return {
            "id": self.id,
            "name": self.name,
            "nodes": self.nodes,
            "connections": self.conns,
            "settings": settings,
            "staticData": None,
            "pinData": {},
            "meta": {"templateCredsSetupCompleted": True, "lce": {"description": self.description}},
            "active": False,
            "tags": [],
        }


def js_str(s):
    """Embed a Python string as a JS string literal."""
    return json.dumps(s)
