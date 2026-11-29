const express = require('express');
const { Product } = require('../models/product');

const router = express.Router();

router.get('/', (req, res) => {
  const sample = new Product({ id: 'prod_1', name: 'Widget', priceCents: 1200, stock: 5 });
  res.json({ products: [sample] });
});

module.exports = router;

