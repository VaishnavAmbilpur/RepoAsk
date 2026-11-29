const express = require('express');
const { requireApiKey } = require('../middleware/auth');
const { taxRate } = require('../config');
const { Order } = require('../models/order');

const router = express.Router();

router.get('/', requireApiKey, (req, res) => {
  res.json({ orders: [] });
});

router.post('/', requireApiKey, (req, res) => {
  const { productId, quantity, unitPrice } = req.body;
  const total = Math.round(quantity * unitPrice * (1 + taxRate));
  const order = new Order({ id: 'ord_1', productId, quantity, total });
  res.status(201).json(order);
});

module.exports = router;

