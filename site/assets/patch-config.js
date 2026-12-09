// Public configuration shared by baaabs.org and maddragonfire.com. Only Stripe's publishable key is public. Never add secret or restricted keys.
(() => {
  const originalPatch = {
    provider: 'stripe', checkoutUrl: 'https://buy.stripe.com/4gM3cvfAU9Jq59JggfcQU02', testCheckoutUrl: '', liveVerified: true,
    buyButtonId: 'buy_btn_1UfoUxGwhPQmXQjf0vynGCyh',
    publishableKey: 'pk_live_51UYF1hGwhPQmXQjfhFciZJDLYMLALOPP7FYULd9ak3pskEZp34ErFi0NcX2YBUAggajE0lbeagpy3tFe9AaHZRRG009oSEoJQi',
    legalSeller: 'Mad Dragon Fire LLC', priceUsd: 5,
    widthInches: 3.5, heightInches: 2,
    priceApproved: true, shippingApproved: true,
    returnsApproved: true, automaticTaxEnabled: true,
    fulfillmentSummary: 'US shipping included. Ships within 3–5 business days; delivery time is additional. All sales final. For an order problem, contact maddragonfire@gmail.com.',
  };

  // The original top-level checkout settings also serve maddragonfire.com.
  const catalog = Object.freeze({
    ...originalPatch,
    editions: [
      {
        id: 'v2', name: 'Second edition',
        description: 'A bright iron-on sheep from the second patch run.',
        photo: 'https://files.stripe.com/links/MDB8YWNjdF8xVVlGMWhHd2hQUW1YUWpmfGZsX2xpdmVfU2VVcFFUWFFiZ3Q4REpIMzlVQVRCajFt00le1JynJV',
        alt: 'The second-edition BAAABS iron-on patch',
        offers: [
          { fulfillmentKey: "V2_SINGLE", quantity: 1, priceUsd: 5, checkoutUrl: 'https://buy.stripe.com/aFaeVd60kcVC6dN8NNcQU04' },
          { fulfillmentKey: "V2_PACK", quantity: 3, priceUsd: 3.50, checkoutUrl: 'https://buy.stripe.com/fZufZhfAU5tadGf5BBcQU03' },
        ],
      },
      {
        id: 'v1', name: 'Original edition',
        description: 'The original embroidered black sheep with rainbow lettering and a white stitched border.',
        photo: '/assets/images/patch/baaabs-patch-photo.jpg',
        scalePhoto: '/assets/images/patch/baaabs-patch-scale.jpg',
        widthInches: originalPatch.widthInches, heightInches: originalPatch.heightInches,
        alt: 'The original BAAABS patch with a white stitched edge and rainbow lettering on wood',
        offers: [{ fulfillmentKey: "PATCH", quantity: 1, maxQuantity: 5, priceUsd: originalPatch.priceUsd, checkoutUrl: originalPatch.checkoutUrl }],
      },
    ],
  });
  if (typeof window !== "undefined") window.BAAABS_PATCH = catalog;
  if (typeof module !== "undefined") module.exports = catalog;
})();
