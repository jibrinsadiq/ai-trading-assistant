# Power Automate flow: Monday brief to Teams (documented, not built)

Production replaces the Streamlit "Monday brief" page with this flow.

```
Recurrence trigger: Monday 06:00 (Europe/London)
  -> HTTP  POST {API}/briefs/run                  (auth: Entra ID app registration, service account with head_of_trading "briefs.run")
       returns {batch_id, approval_id, ready[], held[]}
  -> Teams: post approval card to the Head of Trading
       "Approve batch {batch_id}: {ready} ready, {held} held for analyst review"
       on Approve  -> HTTP POST {API}/approvals/{approval_id} {"approved": true}    (head_of_trading token; API re-checks role)
       on Reject   -> HTTP POST {API}/approvals/{approval_id} {"approved": false}
  -> Apply to each manager in ready[]:
       HTTP GET {API}/briefs/{manager_id}        -> {status, card}
       Condition: status == "sent"
         Teams "Post adaptive card in a chat or channel" -> body = card   (to the manager)
  -> Held briefs: Teams message to the analyst channel with a link to the review page;
       the analyst calls POST {API}/briefs/{brief_id}/review {"release": true|false};
       a second flow (trigger: every 15 min, Mon) posts any newly "sent" card.
```

Notes
- The API never sends a held brief: release requires the analyst role, and the batch must already be approved by head_of_trading.
- The paused approval lives in the LangGraph SQLite checkpointer (Cosmos DB in production), so the flow can resume hours later or after a restart.
- The Adaptive Card schema is version 1.5 (`app/cards.py`). Teams renders it as is.
- Secrets for the flow (client id/secret) live in Key Vault, referenced from the Power Automate connection.
