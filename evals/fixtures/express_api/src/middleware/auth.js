const { apiKeyHeader } = require('../config');

function requireApiKey(req, res, next) {
  const key = req.headers[apiKeyHeader];
  if (!key || key !== process.env.SHOP_API_KEY) {
    return res.status(401).json({ error: 'Invalid API key' });
  }
  next();
}

module.exports = { requireApiKey };

