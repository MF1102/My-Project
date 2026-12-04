import { _supabase } from './clientSupabase_19.js';

let products_19 = [];

const Items = document.querySelector('.items');
const Item = document.querySelector('.item');
console.log(Items);
console.log(Item);

const store = async () => {
  try {
    let { data, error } = await _supabase
      .from('store_f2_19')
      .select('*')
      .eq('category_id', 4);
    console.log('woman data', data);
    // 使用 slice() 方法取得前四筆資料
    let firstFourItems = data.slice(0, 4);
    return firstFourItems;
  } catch (error) {
    console.log(error);
  }
};

const store1 = async () => {
  try {
    let { data, error } = await _supabase
      .from('store_f2_19')
      .select('*')
      .eq('category_id', 1);
    console.log('hat data', data);
    // 使用 slice() 方法取得前四筆資料
    let firstFourItems = data.slice(0, 4);
    return firstFourItems;
  } catch (error) {
    console.log(error);
  }
};

const displayMenuItems = (menu) => {
  let displayMenu = menu
    .map((item) => {
      //map用來創造陣列
      const { id, name, category_id, price, local_img, remote_img } = item;
      return ` <div class="collection-item">
        <img class="image" src=${remote_img} />
        <div class="collection-footer">
          <span class="name">${name}</span>
          <span class="price">${price}</span>
        </div>
        <button class="custom-button">Add to Cart</button>
      </div>`;
    })
    .join(''); //將return從陣列變字串
  // console.log('displayMenu', displayMenu);
  Items.innerHTML = displayMenu;
};

const displayMenuItem = (menu) => {
  let displayMenu = menu
    .map((item) => {
      //map用來創造陣列
      const { id, name, category_id, price, local_img, remote_img } = item;
      return ` <div class="collection-item">
        <img class="image" src=${remote_img} />
        <div class="collection-footer">
          <span class="name">${name}</span>
          <span class="price">${price}</span>
        </div>
        <button class="custom-button">Add to Cart</button>
      </div>`;
    })
    .join(''); //將return從陣列變字串
  // console.log('displayMenu', displayMenu);
  Item.innerHTML = displayMenu;
};

document.addEventListener('DOMContentLoaded', async () => {
  const data = await store();
  const data1 = await store1();
  displayMenuItems(data);
  displayMenuItem(data1);
});
