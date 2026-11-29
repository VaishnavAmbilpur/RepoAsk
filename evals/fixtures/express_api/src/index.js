const express = require('express');
const ordersRouter = require('./routes/orders');
const productsRouter = require('./routes/products');
const { port } = require('./config');

const app = express();
app.use(express.json());
app.use('/api/orders', ordersRouter);
app.use('/api/products', productsRouter);

app.get('/health', (req, res) => res.json({ ok: true }));
app.listen(port, () => console.log(`Listening on ${port}`));

