
# External Platform: ThingsBoard

ThingsBoard is an external IoT platform and dashboard used for:

- Visualizing raw sensor telemetry (time-series charts).
- Managing alarms with built-in workflow (acknowledge, clear).
- Configuring dashboards and widgets.
- Displaying AI-generated insights via device attributes.

## Role in PdM PoC

**Updated Architecture (Decision 007):**

ThingsBoard has been moved from M5 to **M1** and now serves as the primary UI for the PoC, replacing the originally planned custom dashboard-api + web-ui.

### M1 Scope (Current)

- **Telemetry Visualization:**
  - Display real-time sensor readings via time-series charts.
  - Collapsible views by system (plumbing, hvac, electrical).
  
- **Alarm Management:**
  - Alarm triage dashboard showing all active alarms.
  - Filtering by severity, system, status.
  - Status updates (acknowledge, clear) via UI.
  
- **AI Insights:**
  - Display AI-generated insights as device attributes.
  - Custom widget or attribute table showing summary, likely cause, recommended action, confidence, rationale.
  
- **Demo Mode:**
  - Trigger button or API endpoint to start demo scenarios.

### M5+ (Future)

- Advanced rule chains for automated responses.
- Multi-tenant configuration.
- Custom widgets with sophisticated visualizations.
- Integration with external notification systems (Email, SMS, Mobile Push).

## Integration Approach

**Service:** `thingsboard-bridge`

The `thingsboard-bridge` service acts as the integration layer:

1. **Telemetry Forwarding:**
   - Consumes `sensor.normalized` from Kafka.
   - Forwards to ThingsBoard via REST API: `POST /api/v1/{deviceToken}/telemetry`

2. **Alarm Creation:**
   - Consumes `alerts.created` from Kafka.
   - Creates ThingsBoard alarms via REST API: `POST /api/alarm`
   - Maps PdM priority_score → ThingsBoard severity levels.
   - Maps PdM status (NEW/ACK/RESOLVED) → ThingsBoard alarm status.

3. **AI Insight Attributes:**
   - Updates device server-side attributes with AI insights.
   - Uses REST API: `POST /api/plugins/telemetry/DEVICE/{deviceId}/attributes/SERVER_SCOPE`

## Device Model

Each sensor in the PoC becomes a ThingsBoard device:

- **Device name:** sensor_id (e.g., `LEAK_SENSOR_01`)
- **Device type:** system (e.g., `plumbing`, `hvac`, `electrical`)
- **Server-side attributes:**
  - Static: floor, location, system
  - Dynamic: ai_summary, ai_likely_cause, ai_recommended_action, ai_confidence, ai_severity_rationale
- **Telemetry:** time-series sensor value

## Deployment

- ThingsBoard Community Edition runs as a Docker container.
- Added to `docker-compose.yml` alongside other PoC services.
- Uses Postgres as its backend database.
- Accessible at `http://localhost:9090`
- Default credentials: `tenant@thingsboard.org` / `tenant`

## Configuration Tasks

See `docs/TASK_BOARD.md` tasks TB1-TB5 for detailed setup:

- TB1: Add to docker-compose
- TB2: Configure device profiles and alarm types
- TB3: Create alarm triage dashboard
- TB4: Create alert detail dashboard
- TB5: Configure demo mode trigger

## Implementation Notes

- Use REST API (not MQTT) for simpler authentication and device management.
- Cache device access tokens to reduce API calls.
- Handle ThingsBoard unavailability gracefully (log and continue).
- For M1, assume single tenant (default tenant in ThingsBoard).

## References

- ThingsBoard docs: https://thingsboard.io/docs/
- REST API reference: https://thingsboard.io/docs/reference/rest-api/
- Dashboard widgets: https://thingsboard.io/docs/user-guide/ui/widgets/
- Alarm management: https://thingsboard.io/docs/user-guide/alarms/