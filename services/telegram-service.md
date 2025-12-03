# Service: telegram-service

## Responsibility

Send Telegram notifications for important alerts.

## Milestone M1 Scope

Send notifications for HIGH severity leak alerts.

Behaviors:

- Consume `alerts.created` from Kafka.
- For each alert with `severity` in {HIGH, CRITICAL}:

  - Query Postgres `users` for active users.
  - For each user:
    - Compose a message string, e.g.:

      `"HIGH alert: possible slow water leak at Basement pump room (LEAK_SENSOR_01). Inspect zone and close valve if leak is confirmed."`

    - Send via Telegram Bot API using `telegram_chat_id`.

- Log successes and failures.

Interfaces:

- Input:
  - Kafka topic: `alerts.created`.
- Output:
  - Telegram Bot API HTTP requests.
  - Logs for observability.

Configuration (env variables):

- `TELEGRAM_BOT_TOKEN`
- Possibly default `TEST_TELEGRAM_CHAT_ID` for M1.

Error Handling:

- On Telegram API failure:
  - Log error with alert ID and chat ID.
  - Optionally retry a small fixed number of times.