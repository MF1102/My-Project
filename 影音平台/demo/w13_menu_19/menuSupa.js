// import menu from './data_19.js';
// const url = './api/data_19.json';
import { _supabase } from './clientSupabase_19.js';

let menu = [];

const sectionCenter = document.querySelector('.section-center');
const btnContainer = document.querySelector('.btn-container');

const fetchData = async () => {
  try {
    let { data, error } = await _supabase.from('menu_19').select('*');
    console.log('fetch data', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

console.log('menu', menu);

const displayMenuItems = (menu) => {
  let displayMenu = menu
    .map((item) => {
      //map用來創造陣列
      const { id, title, category, price, remote_img, descrip } = item;
      return ` <article class="menu-item">
    <img
      src=${remote_img}
      alt="buttermilk"
      pancakes=""
      class="photo"
    />
    <div class="item-info">
      <header>
        <h4>${title}</h4>
        <h4 class="price">$${price}</h4>
      </header>
      <p class="item-text">
        ${descrip}
      </p>
    </div>
  </article>`;
    })
    .join(''); //將return從陣列變字串
  // console.log('displayMenu', displayMenu);
  sectionCenter.innerHTML = displayMenu;
};

const MenuCategories = new Set(
  menu.map((item) => {
    return item.category;
  })
);

const categories = ['all', ...MenuCategories];

const displayMenuButtons = (categories) => {
  let displayButtons = categories
    .map((category) => {
      return `<button type="button" class="filter-btn" data-id="${category}">${category}</button>\n`;
    })
    .join('');
  // console.log('displayButtons\n', displayButtons);
  btnContainer.innerHTML = displayButtons;

  const filterBtns = document.querySelectorAll('.filter-btn');
  console.log('filterBtns', filterBtns);
  filterBtns.forEach((btn) => {
    //foreach用來修改陣列
    btn.addEventListener('click', (e) => {
      console.log('data-id', e.currentTarget.dataset.id);
      const category = e.currentTarget.dataset.id;
      const filterMenu = menu.filter((item) => item.category === category); //fliter用於過濾
      if (category === 'all') {
        displayMenuItems(menu);
      } else {
        displayMenuItems(filterMenu);
      }
    });
  });
};

window.addEventListener('DOMContentLoaded', async () => {
  menu = await fetchData();
  displayMenuItems(menu);
  displayMenuButtons(categories);
});
