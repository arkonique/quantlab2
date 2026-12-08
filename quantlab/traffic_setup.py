"""Local roadway setup metadata; reading this page never contacts a provider."""
from .us_traffic_data import SOURCE_IDS, STATE_PROVIDERS, coverage


REQUEST_URLS = {
    "penndot_traffic": "https://paiedprod.powerappsportals.us/DataFeedRequestForm/",
    "minnesota_511": "https://docs.google.com/forms/d/e/1FAIpQLScnYcXUYMvsfsVw5pBs2l_oZCqczxaepFVlgEJAP4aP3aASjw/viewform",
}


def metadata(catalog):
    states = coverage()
    state_codes = {}
    for row in states:
        identifiers = [row["camera_source_id"], *row["registered_state_event_source_ids"],
                       *row["regional_event_source_ids"], *row["additional_agency_event_source_ids"]]
        for identifier in identifiers:
            if identifier:
                state_codes.setdefault(identifier, set()).add(row["state"])
    providers = []
    for source in catalog:
        identifier = source["id"]
        if identifier not in SOURCE_IDS and identifier not in {"us_road_activity", "ontario_511"}:
            continue
        registry = STATE_PROVIDERS.get(identifier, {})
        providers.append({"source_id": identifier,
            "state_codes": ["ON"] if identifier == "ontario_511" else sorted(state_codes.get(identifier, set())),
            "registration_url": REQUEST_URLS.get(identifier, registry.get("registration_url", source["docs_url"])),
            "docs_url": source["docs_url"]})
    return {"schema": "quantlab2.traffic-setup.v1", "providers": providers, "coverage": states}
