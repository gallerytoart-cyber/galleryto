# Galleryto studio pilot

The landing page keeps the intro alongside Explore. Twelve included style
recipes use original abstract covers, not customer images or promised output
examples. Existing admin-curated reference photos remain available. Use only
images cleared for public use; replace the abstract covers with labeled real
results only after obtaining consent.

The result actions compare style inspiration versus output, or before versus
after in restoration. Full-size opens the original result file. Adjust/remake
and variation reuse inputs in the originating tab, create a new order and
do not overwrite the original. They are not pixel-local edits. On reload,
downloads and comparison remain, but resubmission requires reselecting inputs.
An actual image-provider trial and mobile visual validation remain required
before deployment.

Set GALLERYTO_PROVIDER_DAILY_REQUEST_CAP to a conservative amount (default 60).
It is one installation-wide count per UTC day stored in queue.sqlite. Every
real image POST consumes one slot including compatibility retries, an
automatic correction, a timed-out request and a rejected request. Mock calls
and provider model listings don't consume it. A blocked correction leaves
the first successful result intact. It is not a monetary ceiling; also
configure the provider's spending limit. Do not horizontally scale across
independent /data volumes expecting one shared cap.

## Paid offering to test (no checkout in this branch)

- Portrait pack: three selected styles for one person, three delivered
  outputs, one round of adjustments. Test as a manual service first; measure
  time, image calls, and approval before setting a price.
- Studio edition: setup on the client's domain, brand palette, curated
  recipes and an operator handover. Keep the initial pilot invite-only;
  quote installation separately from ongoing provider and hosting costs.
