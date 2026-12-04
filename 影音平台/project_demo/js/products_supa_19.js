// import { products_19, all_products_19 } from './p1_data_19.js';

import { _supabase } from './clientSupabase_19.js';

console.log('_supabase', _supabase);

let products_19 = [];

const getProductsSupabase_19 = async () => {
  try {
    let { data, error } = await _supabase
      .from('products_19')
      .select('*, company_19(*)');
    return data;
  } catch (error) {
    console.log(error);
  }
};

const productContainer = document.querySelector('.products-container');
const companyBtns = document.querySelectorAll('.company-btn');

// console.log('products_19', products_19);

const displayProducts = (products) => {
  let productsContent = products
    .map((product) => {
      const { title, price, remoteImg } = product;
      return `<div class="single-product">
      <img
        src=${remoteImg}
        class="single-product-img img"
        alt=${title}
      />
      <footer>
        <h3 class="name">${title}</h3>
        <span class="price">${price}</span>
      </footer>
    </div>`;
    })
    .join('');
  productContainer.innerHTML = productsContent;
};

companyBtns.forEach((btn) => {
  btn.addEventListener('click', async (e) => {
    const companyName = e.currentTarget.dataset.id;
    console.log('companyName', companyName);
    const products = await getProductsSupabase_19();
    if (companyName === 'all') {
      products_19 = products;
    } else {
      products_19 = products.filter(
        (product) => product.company_19.name === companyName
      );
      console.log(`${companyName} products`, products_19);
    }
    displayProducts(products_19);
  });
});

// async代表非同步，搭配await一起使用
document.addEventListener('DOMContentLoaded', async () => {
  products_19 = await getProductsSupabase_19();
  displayProducts(products_19);
});
