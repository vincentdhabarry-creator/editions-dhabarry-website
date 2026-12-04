const Stripe = require("stripe");
const { Resend } = require("resend");
const { createDownloadToken } = require("./_lib/downloadToken");
const { PRODUCTS } = require("./download");

const config = {
  api: {
    bodyParser: false, // la vérification de signature Stripe exige le corps brut de la requête
  },
};

function readRawBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (chunk) => chunks.push(chunk));
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

// Le fichier n'est jamais joint tel quel : on envoie un lien de téléchargement
// signé, à durée limitée (72h), qui génère un PDF filigrané au nom de
// l'acheteur au moment du clic (voir api/download.js). Ça évite qu'un lien
// fixe circule indéfiniment et rend le fichier traçable s'il est partagé.
// Le tier "solo" (ebook seul) ne donne pas accès au workbook : ce fichier
// est filtré de la liste de liens envoyée par email pour ce tier.
const FILES_EXCLUDED_FOR_SOLO = ["workbook"];

async function sendEbookEmail(toEmail, sessionId, siteUrl, tier) {
  const resend = new Resend(process.env.RESEND_API_KEY);

  if (!process.env.DOWNLOAD_LINK_SECRET) {
    throw new Error("DOWNLOAD_LINK_SECRET manquante : impossible de générer un lien de téléchargement sécurisé.");
  }

  const token = createDownloadToken({ sessionId, secret: process.env.DOWNLOAD_LINK_SECRET });

  const entries = Object.entries(PRODUCTS).filter(
    ([fileId]) => !(tier === "solo" && FILES_EXCLUDED_FOR_SOLO.includes(fileId))
  );

  const links = entries
    .map(([fileId, product]) => {
      const url = `${siteUrl}/api/download?file=${fileId}&token=${encodeURIComponent(token)}`;
      return `<p><a href="${url}" style="display:inline-block;padding:10px 20px;background:#0b1b33;color:#fff;text-decoration:none;border-radius:4px;margin:4px 0;">${product.label}</a></p>`;
    })
    .join("\n");

  await resend.emails.send({
    from: process.env.FROM_EMAIL || "Editions Dhabarry <onboarding@resend.dev>",
    to: toEmail,
    subject: "Votre ebook — L'Intelligence Émotionnelle",
    html: `
      <p>Merci pour votre achat auprès des Éditions Dhabarry !</p>
      <p>Votre programme <strong>L'Intelligence Émotionnelle au quotidien</strong> vous attend, personnalisé à votre nom :</p>
      ${links}
      <p style="font-size:12px;color:#666;">Ces liens sont valables 72 heures. Passé ce délai, contactez-nous pour en recevoir de nouveaux.</p>
      <p>Bonne lecture,<br/>Editions Dhabarry</p>
    `,
  });
}

module.exports = async function handler(req, res) {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).end("Méthode non autorisée.");
  }

  if (!process.env.STRIPE_SECRET_KEY || !process.env.STRIPE_WEBHOOK_SECRET) {
    console.error("Webhook Stripe appelé mais STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET manquantes.");
    return res.status(500).end("Webhook non configuré.");
  }

  const stripe = Stripe(process.env.STRIPE_SECRET_KEY);
  const signature = req.headers["stripe-signature"];
  const rawBody = await readRawBody(req);

  let event;
  try {
    event = stripe.webhooks.constructEvent(rawBody, signature, process.env.STRIPE_WEBHOOK_SECRET);
  } catch (err) {
    console.error("Signature webhook Stripe invalide:", err.message);
    return res.status(400).send(`Webhook Error: ${err.message}`);
  }

  if (event.type === "checkout.session.completed") {
    const session = event.data.object;
    const customerEmail = session.customer_details && session.customer_details.email;
    const siteUrl = process.env.SITE_URL || `https://${req.headers.host}`;
    const tier = (session.metadata && session.metadata.tier) || "duo";

    if (customerEmail) {
      try {
        await sendEbookEmail(customerEmail, session.id, siteUrl, tier);
      } catch (err) {
        console.error("Échec de l'envoi de l'ebook par email:", err);
        return res.status(500).send("Email delivery failed");
      }
    } else {
      console.error("checkout.session.completed sans email client:", session.id);
    }
  }

  return res.status(200).json({ received: true });
};

module.exports.config = config;
