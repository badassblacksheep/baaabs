const origin = 'https://baaabs.org';
const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const money = value => dollars.format(value).replace(/\.00$/, '');
const html = value => String(value).replaceAll('&', '&amp;').replaceAll('"', '&quot;')
  .replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const route = edition => '/patch/' + edition.id + '/';

function priceLabel(offer) {
  const price = money(offer.priceUsd);
  return offer.quantity === 1 ? price + ' each'
    : offer.quantity + ' for ' + money(offer.quantity * offer.priceUsd) + ' (' + price + ' each)';
}

function layout({ path, title, description, photo, alt, main, nav, edition }) {
  const canonical = origin + path;
  const imageUrl = new URL(photo, canonical).href;
  return `<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#080710">
<title>${html(title)}</title><meta name="description" content="${html(description)}"><link rel="canonical" href="${canonical}">
<meta property="og:type" content="${edition ? 'product' : 'website'}"><meta property="og:url" content="${canonical}">
<meta property="og:title" content="${html(title)}"><meta property="og:description" content="${html(description)}">
<meta property="og:image" content="${html(imageUrl)}"><meta property="og:image:alt" content="${html(alt)}"><meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/assets/typography.css"><link rel="stylesheet" href="/assets/launch.css?v=word-art">
<link rel="stylesheet" href="/assets/flock-nav.css"><link rel="stylesheet" href="/assets/patch-editions.css">
<script defer src="/assets/patch-config.js?v=editions"></script><script defer src="/assets/patch.js?v=editions"></script>
</head><body data-storefront="baaabs" data-patch-page="${edition ? html(edition.id) : 'shop'}">
<a class="skip" href="#main">Skip to patches</a>
<header class="flock-header"><a class="flock-home" href="/" aria-label="BAAABS home"><img src="/assets/brand/baaabs-wordmark-glow.svg" alt="BAAABS" width="150" height="37"></a>
${nav}</header>
<main id="main" class="patch-shop">${main}</main>
<footer><a href="/">Meet BAAABS</a><a href="/costs/patches/breakdown/">Patch production costs</a><small>Privately owned. Community supported.</small></footer>
</body></html>
`;
}

export function buildPatchPages(config, checkoutLink, mainNavigation) {
  const pages = new Map();
  const cards = [];
  for (const edition of config.editions) {
    const { id, name, description, photo, alt, offers } = edition;
    if (!/^v\d+$/.test(id) || !offers.length || pages.has(route(edition).slice(1) + 'index.html'))
      throw Error('Invalid patch edition: ' + id);
    const photoTag = `<img src="${html(photo)}" alt="${html(alt)}">`;
    const path = route(edition);
    const page = path.slice(1) + 'index.html';
    const prices = offers.map(priceLabel).join(' · ');
    cards.push(`<article class="patch-card">
<a href="${path}" class="patch-photo" aria-label="View ${html(name)}">${photoTag}</a>
<p class="version">${html(id.toUpperCase())}</p><h2>${html(name)}</h2>
<p class="offer-line">${html(prices)}</p><a class="button" href="${path}">Shop ${html(id.toUpperCase())}</a>
</article>`);

    const buttons = offers.map((offer, index) => {
      if (!Number.isSafeInteger(offer.quantity) || offer.quantity < 1) throw Error('Invalid patch offer quantity');
      const link = checkoutLink({ ...config, ...offer }, false, 'baaabs');
      if (!link) return '<span>Checkout unavailable</span>';
      const label = offer.maxQuantity ? 'Buy patches · ' + money(offer.priceUsd) + ' each'
        : 'Buy ' + offer.quantity + (offer.quantity === 1 ? ' patch' : ' patches') + ' · ' + money(offer.priceUsd * offer.quantity);
      return `<a class="button" data-patch-offer="${index}" href="${html(link)}">${html(label)}</a>`;
    }).join('\n');
    const scale = edition.scalePhoto ? `<details><summary>See the patch beside a lighter</summary>
<figure><img src="${html(edition.scalePhoto)}" loading="lazy" alt="Original BAAABS patch beside a blue lighter">
<figcaption>${edition.widthInches}″ wide × ${edition.heightInches}″ tall. Lighter shown for scale.</figcaption></figure></details>` : '';
    const adjustable = offers.find(offer => offer.maxQuantity);
    const details = `<a class="back" href="/patch/">All patches</a>
<div class="edition-view"><div><figure class="patch-photo">${photoTag}</figure>${scale}</div>
<section><p class="version">BAAABS patch · ${html(id.toUpperCase())}</p><h1>${html(name)}</h1>
<p>${html(description)}</p><p class="offer-line"><strong>${html(prices)}</strong><br>US shipping included.</p>
${adjustable ? `<p>Choose 1–${adjustable.maxQuantity} patches at checkout.</p>` : ''}
<div class="offer-buttons">${buttons}</div><small id="checkout-status" role="status">Secure checkout through Stripe.</small>
<div class="terms"><details><summary>Shipping &amp; returns</summary><p>${html(config.fulfillmentSummary)}</p></details>
<details><summary>Who is the seller?</summary><p>Sold by <a href="https://maddragonfire.com/">${html(config.legalSeller)}</a>. Patch sales help fund my mutant vehicle build.</p></details>
<button class="quiet share" id="share-patch" type="button" hidden>Share this patch</button><small id="share-status" role="status"></small></div></section></div>`;
    pages.set(page, layout({ path, title: name + ' · BAAABS patch ' + id, description, photo, alt,
      main: details, nav: mainNavigation(page), edition }));
  }
  const summary = 'Wear a little sheep. Help build a big one.';
  pages.set('patch/index.html', layout({ path: '/patch/', title: 'The patches · BAAABS', description: summary,
    photo: config.editions[0].photo, alt: config.editions[0].alt, nav: mainNavigation('patch/index.html'),
    main: `<h1>The patches<span>.</span></h1><p class="intro">${summary} US shipping included.</p>
<div class="patch-grid">${cards.join('\n')}</div>` }));
  return pages;
}

