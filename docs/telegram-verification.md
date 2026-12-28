# Manual Telegram verification

Run live verification only after the owner explicitly approves the test bot, private test chat, and one outbound test message. Use a dedicated test bot without a webhook or another update consumer. Use synthetic text and inject the token from the approved secret store into a private Python session. Keep the token, chat ID, messages, and raw responses out of terminal transcripts, logs, the repository, and PRs.

1. Open a private chat with the test bot and send a synthetic marker. Obtain the expected private chat ID through the owner's approved private channel before authorizing a reply.
2. In the private session, construct the client and verify authentication, then fetch the queued updates.

   ```python
   from marketplace_agent.telegram import TelegramClient

   client = TelegramClient()
   client.get_me()
   batch = client.get_updates()
   ```

3. Compare the received marker and numeric chat ID locally with the expected fixture. Once processed, fetch again with `client.get_updates(offset=batch.next_offset)` and confirm that the original update ID is absent.
4. Call `client.send_message(authorized_chat_id=approved_chat_id, text="Synthetic verification reply")` with the separately approved ID. Confirm that the reply arrives once as plain text in the approved chat. If delivery is uncertain, check the chat before attempting another send.
5. Record only pass or fail and any sanitized exception category. End the session and remove its injected credentials.

Mocked tests cover authentication failures, rate limits, malformed responses, and network failures. Keep failure injection in local tests.
