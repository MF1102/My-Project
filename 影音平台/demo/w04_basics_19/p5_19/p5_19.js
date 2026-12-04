import { tours_19 } from './data_19.js';

console.log('tours_19', tours_19);

const section = document.querySelector('.section-center');

const displayTours_19 = () => {
  const toursInfo = tours_19
    .map((tour) => {
      const { id, info, local_img, name, price } = tour; //帶入陣列中的id, info, local_img, name, price
      return `
        <article class="single-tour">
        <img src="${local_img}" alt=${name}/>
        <footer>
          <div class="tour-info">
            <h4>${name}</h4>
            <h4 class="tour-price">$${price}</h4>
          </div>
          <p>
            ${info}
          <button>read more</button>
          </p>
          <button class="delete-btn">not interested</button>
        </footer>
      </article>
        `;
    })
    .join('');
  section.innerHTML = toursInfo; //將return裡的內容轉成網站
};

window.addEventListener('DOMContentLoaded', () => {
  displayTours_19();
});
