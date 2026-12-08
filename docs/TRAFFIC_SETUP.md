# Traffic feed settings

Open **Setup → Traffic feeds** to add state or provincial credentials as they arrive. Choose one provider, enter its issued API key or feed credentials, confirm permitted personal research/storage/display, then select **Save credentials**. Other providers remain unconfigured.

California and New York are pinned at the top as **No API key** feeds. **Open source** selects the existing provider in Sources without making a request. Ontario is pinned beside them with its issued-key setup.

Saved values are never displayed. Leave a field blank to keep its existing value. **Clear entered values** clears unsaved text and retains the encrypted saved values. Entered values remain only in the open form and are cleared on successful save or navigation away.

PennDOT and Minnesota use usernames/passwords issued for their specific data feeds. These forms do not ask for website passwords. Minnesota access must authorize the JSON REST endpoint; XML credentials are not assumed to work. Registration and access-request links appear with each provider.

Saving makes no provider request. **Test saved connection** is a separate action: it uses the provider's bounded sample request and retains validation evidence and any returned snapshot. Save or clear edits before testing. A saved credential is not evidence of provider access, camera availability or complete state coverage.

**Keyless coverage** lists working adapters that do not require API credentials. Configure permitted use and fetch a chosen feed through Sources or a Workflow source node. Opening Traffic feeds never creates connections for them.

The expandable US table reports the bundled capability registry for all 50 states and DC. A state entry does not mean there is an adapter or key field for every state. Work-zone feeds, current camera inventories, event feeds and annual road activity have different scopes. None establishes complete road coverage or a historical camera archive. Ontario appears separately in the credential list.

The existing full setup wizard remains available for all data sources.
