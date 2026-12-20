from openai import OpenAI

client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
message =[
        {
            "role": "system",
            "content": (
                "You are an incident planning agent. Given an alert, output a JSON task graph — an ordered\n"
                "list of investigation subtasks. Each task must have:\n"
                "  \"id\":     unique short label\n"
                "  \"action\": one of classify_incident | gather_evidence | lookup_runbook | check_deploy_history | synthesise\n"
                "  \"type\":   \"fixed\" (deterministic lookup, no LLM) or \"open-ended\" (requires LLM reasoning)\n"
                "  \"args\":   dict of arguments known at planning time (can be empty if unknown until runtime)\n"
                "  \"reason\": one sentence explaining why this task is needed\n\n"
                "Return only valid JSON — a list of task objects, nothing else."
            ),
        },
        {
            "role": "user",
            "content": (
                "Alert: ALERT: payment-api pod restarted 3 times in 10 minutes. Last exit code 137. Severity: P1.\n\n"
                "Decompose this into an ordered investigation task graph.\n"
                "Typical sequence: classify → gather_evidence → lookup_runbook → (optional) check_deploy_history → synthesise\n"
                "Label classify_incident and gather_evidence as \"fixed\".\n"
                "Label lookup_runbook, check_deploy_history, and synthesise as \"open-ended\".\n\n"
                "Args guidance (use exactly these key names):\n"
                "  classify_incident:    {\"args\": {}}   — alert is injected at runtime, leave args empty\n"
                "  gather_evidence:      {\"args\": {}}   — service/category filled from classify result at runtime\n"
                "  lookup_runbook:       {\"args\": {}}   — filled from classify result at runtime\n"
                "  check_deploy_history: {\"args\": {}}   — filled from classify result at runtime\n"
                "  synthesise:           {\"args\": {}}   — open-ended, no pre-planned args needed"
            ),
        },
    ]

print("Sending request to Ollama LLM... %s" % message)

response = client.chat.completions.create(
    model="llama3.1:8b",
    messages=message
)

print("Response from Ollama LLM:---")
print(response.choices[0].message.content)