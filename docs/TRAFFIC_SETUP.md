# Traffic feed settings

Open **Setup → Traffic feeds** to configure state and provincial traffic credentials one provider at a time as access keys arrive. Pick a provider, enter its issued API key or feed credentials, confirm permitted personal research, local storage, and display rights, and click **Save credentials**. All other providers remain untouched and unconfigured.

## Pinned feeds and credential handling

California and New York appear pinned at the top as **No API key** feeds; clicking **Open source** opens the provider directly in **Sources** without issuing a network call. Ontario is pinned beside them with its issued-key setup form.

Saved secrets are never displayed back in the UI. Leave any credential field blank to preserve the existing encrypted value in the local vault, or click **Clear entered values** to wipe unsaved form text while keeping stored credentials intact. Unsaved entries exist only in memory inside the open form and clear automatically upon saving or leaving the view.

PennDOT and Minnesota require dedicated usernames and passwords issued specifically for their data feeds rather than general website logins. Minnesota credentials must authorize the JSON REST endpoint—XML-only feed credentials are not assumed to work. Registration, documentation, and terms links are displayed directly alongside each provider form.

## Local save versus live connection testing

Clicking **Save credentials** stays completely local and makes no external request. **Test saved connection** is an explicit separate step that runs the provider's bounded sample query, storing validation evidence and any returned snapshot locally. Save or clear pending form edits before running a test. Storing a credential never proves active provider access, live camera availability, or complete statewide coverage.

## Keyless adapters and US capability registry

The **Keyless coverage** (or **Other keyless coverage**) section lists working public adapters that require no API credentials. Configure permitted usage and fetch them from **Sources** or from a **Research** canvas data-source node—opening **Traffic feeds** never creates connections automatically.

The collapsible **US coverage · 50 states + DC** table displays the bundled capability registry across all 50 states and the District of Columbia, distinguishing approved work-zone feeds, camera adapters, other state/regional event feeds, and annual road-activity coverage. Having a jurisdiction row does not mean an implemented adapter or credential form exists for every state; feed types differ in geographic and operational scope, and none guarantees full highway coverage or a historical camera archive. Ontario is listed separately in the credential roster.

For all 140 catalog sources—including non-traffic market, macroeconomic, and alternative data providers—the full **Setup → Setup wizard** remains available.
