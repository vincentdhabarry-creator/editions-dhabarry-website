const Stripe = require("stripe");

const TIERS = {
  solo: {
    name: "L'Intelligence émotionnelle au quotidien — Editions Dhabarry",
    description: "Ebook (PDF mobile, PDF standard, EPUB) — livraison immédiate par email après paiement.",
    unitAmount: 1990, // 19,90 € in cents
    currency: "eur",
  },
  duo: {
    name: "L'Intelligence émotionnelle au quotidien + Workbook — Editions Dhabarry",
    description:
      "Ebook (PDF mobile, PDF standard, EPUB) + Workbook pratique 64 pages — livraison immédiate par email après paiement.",
    unitAmount: 2490, // 24,90 € in cents
    currency: "eur",
  },
};

module.exports = async function handler(req, res) {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).json({ error: "Méthode non autorisée." });
  }

  if (!process.env.STRIPE_SECRET_KEY) {
    return res.status(500).json({ error: "Paiement non configuré (STRIPE_SECRET_KEY manquante)." });
  }

  let body = req.body;
  if (typeof body === "string") {
    try {
      body = JSON.parse(body || "{}");
    } catch (err) {
      body = {};
    }
  }
  const requestedTier = body && body.tier;
  const tierKey = TIERS[requestedTier] ? requestedTier : "duo";
  const tier = TIERS[tierKey];

  const stripe = Stripe(process.env.STRIPE_SECRET_KEY);
  const siteUrl = process.env.SITE_URL || `https://${req.headers.host}`;

  try {
    const session = await stripe.checkout.sessions.create({
      mode: "payment",
      payment_method_types: ["card"],
      line_items: [
        {
          price_data: {
            currency: tier.currency,
            product_data: {
              name: tier.name,
              description: tier.description,
            },
            unit_amount: tier.unitAmount,
          },
          quantity: 1,
        },
      ],
      metadata: { tier: tierKey },
      success_url: `${siteUrl}/confirmation.html?session_id={CHECKOUT_SESSION_ID}`,
      cancel_url: `${siteUrl}/intelligence-emotionnelle.html`,
    });

    return res.status(200).json({ url: session.url });
  } catch (err) {
    console.error("Erreur création session Stripe (landing IE):", err);
    return res.status(500).json({ error: "Impossible de créer la session de paiement." });
  }
};
