"""Writes workflow-before.json, workflow-step1-field-only.json and workflow-after.json. They differ only in the lines marked FIX."""
import json, os, uuid

HERE = os.path.dirname(os.path.abspath(__file__))

def node(name, type_, ver, pos, params, **extra):
    return {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, name)), "name": name,
            "type": type_, "typeVersion": ver, "position": pos, **extra}

def build(fixed, field_only=False):
    expr = "$json.body.email_address || $json.body.email" if (fixed or field_only) else "$json.body.email"   # FIX 1
    email = "{{ " + expr + " }}"
    cred = {"httpHeaderAuth": {"id": "lead-enrich-cred", "name": "Enrichment service token"}}
    enrich_p = {"method": "POST", "url": "http://host.docker.internal:8780/enrich", "authentication": "genericCredentialType",
                "genericAuthType": "httpHeaderAuth", "sendBody": True, "specifyBody": "json",
                "jsonBody": "={{ JSON.stringify({ email: " + expr + " }) }}", "options": {}}
    enrich_extra = {"credentials": cred}
    if fixed:
        enrich_extra["onError"] = "continueRegularOutput"                                       # FIX 3
    store_extra = {"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 500} if fixed else {}  # FIX 4
    company = "{{ $json.company || 'unknown' }}" if fixed else "{{ $json.company }}"
    nodes = [
        node("Lead form webhook", "n8n-nodes-base.webhook", 2, [0, 200],
             {"httpMethod": "POST", "path": "lead-form", "responseMode": "lastNode", "options": {}},
             webhookId=str(uuid.uuid5(uuid.NAMESPACE_DNS, "lead-form-webhook"))),
        node("Has email?", "n8n-nodes-base.if", 2.2, [220, 200], {"conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": "has-email", "leftValue": "=" + email, "rightValue": "",
                            "operator": {"type": "string", "operation": "notEmpty", "singleValue": True}}],
            "combinator": "and"}, "options": {}}),
        node("Enrich company", "n8n-nodes-base.httpRequest", 4.2, [440, 100], enrich_p, **enrich_extra),
        node("Build record", "n8n-nodes-base.set", 3.4, [660, 100], {"assignments": {"assignments": [
            {"id": "a1", "name": "name", "type": "string", "value": "={{ $('Lead form webhook').item.json.body.name }}"},
            {"id": "a2", "name": "email", "type": "string", "value": "={{ " + expr.replace("$json.body", "$('Lead form webhook').item.json.body") + " }}"},
            {"id": "a3", "name": "company", "type": "string", "value": "=" + company},
        ]}, "options": {}}),
        node("Store in CRM", "n8n-nodes-base.httpRequest", 4.2, [880, 100],
             {"method": "POST", "url": "http://host.docker.internal:8780/crm/contacts", "sendBody": True,
              "specifyBody": "json", "jsonBody": "={{ JSON.stringify($json) }}", "options": {}}, **store_extra),
        node("Notify team", "n8n-nodes-base.httpRequest", 4.2, [1100, 100],
             {"method": "POST", "url": "http://host.docker.internal:8780/notify", "sendBody": True, "specifyBody": "json",
              "jsonBody": "={{ JSON.stringify({ text: 'New lead ' + $('Build record').item.json.name + ' (' + $('Build record').item.json.company + ')' }) }}",
              "options": {}}),
        node("Notify: lead has no email", "n8n-nodes-base.httpRequest", 4.2, [440, 320],
             {"method": "POST", "url": "http://host.docker.internal:8780/notify", "sendBody": True, "specifyBody": "json",
              "jsonBody": "={{ JSON.stringify({ text: 'Lead without email: ' + $('Lead form webhook').item.json.body.name }) }}",
              "options": {}}),
    ]
    conns = {
        "Lead form webhook": {"main": [[{"node": "Has email?", "type": "main", "index": 0}]]},
        "Has email?": {"main": [[{"node": "Enrich company", "type": "main", "index": 0}],
                                [{"node": "Notify: lead has no email", "type": "main", "index": 0}]]},
        "Enrich company": {"main": [[{"node": "Build record", "type": "main", "index": 0}]]},
        "Build record": {"main": [[{"node": "Store in CRM", "type": "main", "index": 0}]]},
        "Store in CRM": {"main": [[{"node": "Notify team", "type": "main", "index": 0}]]},
    }
    return {"name": "Lead form to CRM" + (" (fixed)" if fixed else " (field fixed only)" if field_only else " (broken)"), "nodes": nodes,
            "connections": conns, "settings": {"executionOrder": "v1"}}

if __name__ == "__main__":
    for fixed, field_only, fn in ((False, False, "workflow-before.json"), (False, True, "workflow-step1-field-only.json"),
                                  (True, False, "workflow-after.json")):
        with open(os.path.join(HERE, fn), "w") as f:
            json.dump(build(fixed, field_only), f, indent=2)
        print("wrote", fn)
