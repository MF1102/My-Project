import { _supabase } from './supabase_19.js';
console.log('_supabase', _supabase);


const modal = document.querySelector('#modal');
const modalContent = document.querySelector('#modal-content');
const closeModalBtn = document.querySelector('#close-modal');
const btnContainer = document.querySelector('.btn-container');

closeModalBtn.addEventListener('click', () => {
  modal.classList.remove('active');
});

let cartoon_19 = [];

const getCartoon = async () => {
  try {
    let { data, error } = await _supabase
      .from('cartoon_19')
      .select('*, mutiple_19(*)');
    console.log('cartoon data', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

const getMutiple = async (id) => {
  try {
    let { data, error } = await _supabase
      .from('mutiple_19')
      .select('*')
      .eq('cartoon_id', id);
    console.log('mutiple_19 data', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

const Cards = document.querySelector('.card-container-1');
// console.log('Cards', Cards);

const displayCards = (cards) => {
  let cardsContent = cards
    .map((card) => {
      const { id, title, img, category } = card;
      return `
      <div class="card">
        <img src=${img} alt="" class="card-img">
        <div class="card-body">
            <h2 class="name">${title}</h2>
            <h6 class="des">Lorem ipsum dolor sit amet consectetur.</h6>
            <button class="watchlist-btn" data-id=${id}>More movie</button>
        </div>
      </div>`;
    })
    .join('');
  Cards.innerHTML = cardsContent;

  const watchListBtns = document.querySelectorAll('.watchlist-btn');
  console.log('watchlistBtns', watchListBtns);

  watchListBtns.forEach((btn) => {
    btn.addEventListener('click', async (e) => {
      const watchList = e.currentTarget.dataset.id;
      console.log('watchList', watchList);
      const data = await getMutiple(watchList);
      displayModal(data);
    });
  });
};

// Button
const Category = async () => {
  try {
    let { data, error } = await _supabase.from('cartoon_19').select('category');
    console.log('Category data', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

const displayMenuButtons = (categories, cards) => {
  let displayButtons = categories
    .map((category) => {
      return `<button type="button" class="filter-btn" data-id="${category}">${category}</button>\n`;
    })
    .join('');
  console.log('displayButtons\n', displayButtons);
  btnContainer.innerHTML = displayButtons;

  const filterBtns = document.querySelectorAll('.filter-btn');
  filterBtns.forEach((btn) => {
    //foreach用來修改陣列
    btn.addEventListener('click', (e) => {
      console.log('data-id', e.currentTarget.dataset.id);
      const category = e.currentTarget.dataset.id;
      const filterMenu = cards.filter((item) => item.category === category); //fliter用於過濾
      if (category === 'all') {
        displayCards(cards);
      } else {
        displayCards(filterMenu);
      }
    });
  });
};

const displayModal = (data) => {
  let modalContentHTML = data
    .map((item) => {
      const {id, title, img, category} = item;
      return `
      <div class="card">
        <img src=${img} alt="" class="card-img">
        <div class="card-body">
            <h2 class="name">${title}</h2>
            <h6 class="des">Lorem ipsum dolor sit amet consectetur.</h6>
        </div>
      </div>`
    })
    .join('');
  modalContent.innerHTML = modalContentHTML;
  modal.classList.add('active');  //跳出隱藏式視窗
};

// 監聽
document.addEventListener('DOMContentLoaded', async () => {
  const cartoon_19 = await getCartoon();
  displayCards(cartoon_19);

  // button
  try {
    const data = await Category();
    const MenuCategories = new Set(
      data.map((item) => {
        return item.category;
      })
    );
    const categories = ['all', ...MenuCategories];
    console.log('categories', categories);
    displayMenuButtons(categories, cartoon_19);
  } catch (error) {
    console.error('Error initializing app:', error);
  }
});



// Disney js
const carousel = document.querySelector('.carousel');

let sliders = [];

let slideIndex = 0;

const createSlide = () => {
  if (slideIndex >= movies.length) {
    slideIndex = 0;
  }

  // creating DOM element
  let slide = document.createElement('div');
  let imgElement = document.createElement('img');
  let content = document.createElement('div');
  let h1 = document.createElement('h1');
  let p = document.createElement('p');

  // attaching all element
  imgElement.appendChild(document.createTextNode(''));
  h1.appendChild(document.createTextNode(movies[slideIndex].name));
  p.appendChild(document.createTextNode(movies[slideIndex].des));
  content.appendChild(h1);
  content.appendChild(p);
  slide.appendChild(content);
  slide.appendChild(imgElement);
  carousel.appendChild(slide);

  // setting up image
  imgElement.src = movies[slideIndex].image;
  slideIndex++;

  // setting elements classname
  slide.className = 'slider';
  content.className = 'slide-content';
  h1.className = 'movie-title';
  p.className = 'movie-des';

  sliders.push(slide);

  // adding sliding effect
  if (sliders.length) {
    sliders[0].style.marginLeft = `calc(-${100 * (sliders.length - 2)}% - ${
      30 * (sliders.length - 2)
    }px)`;
  }
};

for (let i = 0; i < 3; i++) {
  createSlide();
}

setInterval(() => {
  createSlide();
}, 3000);

// video cards

const videoCards = document.querySelectorAll('.video-card');

videoCards.forEach((item) => {
  item.addEventListener('mouseover', () => {
    let video = item.children[1];
    video.play();
  });
  item.addEventListener('mouseleave', () => {
    let video = item.children[1];
    video.pause();
  });
});

// cards sliders

let cardContainers = document.querySelectorAll('.card-container');
let preBtns = document.querySelectorAll('.pre-btn');
let nxtBtns = document.querySelectorAll('.nxt-btn');

cardContainers.forEach((item, i) => {
  let containerDimensions = item.getBoundingClientRect();
  let containerWidth = containerDimensions.width;

  nxtBtns[i].addEventListener('click', () => {
    item.scrollLeft += containerWidth - 200;
  });

  preBtns[i].addEventListener('click', () => {
    item.scrollLeft -= containerWidth + 200;
  });
});

// set year
date.innerHTML = new Date().getFullYear();
