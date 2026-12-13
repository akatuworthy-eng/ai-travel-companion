# Flight and accommodation search setup

Roam uses Duffel for provider-backed search only.

## Required environment

Set `DUFFEL_ACCESS_TOKEN` in the Render service's private environment variables. Do not put the token in frontend JavaScript, public source files, issue comments, or chat messages.

Use a Duffel test-mode token while developing. Test tokens begin with `duffel_test_`. Test-mode flight results may include Duffel Airways sandbox offers and do not represent realistic schedules or prices.

## Flights

The UI submits airport IATA codes, dates, passenger count and cabin class to:

- `POST /api/travel/flights/search`

The server calls Duffel's Air Offer Requests API and returns a limited, normalised list of offers. Search responses are not reservations and may expire or change.

## Hotels and stays

Request access to Duffel Stays in the provider dashboard. The UI uses the selected destination's Geoapify coordinates and submits check-in/check-out dates, guest count, room count and search radius to:

- `POST /api/travel/stays/search`

The server calls Duffel's Stays Search API. Search results include a cheapest-rate indication; room/rate details may be incomplete until further provider steps.

## Deliberate limitations

This integration does not create flight orders, hotel bookings, quotes, cancellations or payment intents. No payment card or passenger identity details are collected by Roam. Do not describe a search result as a confirmed booking or guaranteed price.

Before considering any booking workflow, complete provider onboarding, review applicable terms and launch requirements, design a secure payment and refund process, add explicit confirmation steps, and perform provider sandbox testing and security review.

## Verification

- `GET /api/travel/providers` should report whether the token is configured.
- Without a token, the two search routes return HTTP 503 with a configuration message.
- Use the provider's test mode before any live credentials are configured.
- Verify both successful and empty-result searches, invalid dates, unsupported routes, provider timeouts and rate limits.

Official provider documentation:
- [Duffel test mode](https://duffel.com/docs/api/overview/test-mode)
- [Duffel flight offers](https://duffel.com/docs/api/offers)
- [Getting started with Duffel Stays](https://duffel.com/docs/guides/getting-started-with-stays)
- [Duffel Stays search API](https://duffel.com/docs/api/v2/search/stays-search)
