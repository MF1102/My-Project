const modals = document.querySelectorAll('.modal');
const overlay = document.querySelector('.overlay');
const btnCloseModal = document.querySelectorAll('.close-modal');
const btnsOpenModal = document.querySelectorAll('.show-modal');

const openModal = (modalId) => {
  const pModal = document.querySelector(`.${modalId}`);
  pModal.classList.remove('hidden');
  overlay.classList.remove('hidden');
  console.log('pModal', pModal);
};

const closeModal = (Cmodal) => {
  const cModal = document.querySelector(`.${Cmodal}`);
  cModal.classList.add('hidden');
  overlay.classList.add('hidden');
  console.log('Combal', cModal);
};


btnsOpenModal.forEach((btn) => {
  btn.addEventListener('click', (e) => {
    const modalId = e.currentTarget.dataset.id;
    openModal(modalId);
    console.log('modalId', modalId);
  });
});

btnCloseModal.forEach((btn) => {
  btn.addEventListener('click', (e) => {
    const Cmodal = e.currentTarget.dataset.id;
    closeModal(Cmodal);
    console.log('Cmodal', Cmodal);
  });
});

overlay.addEventListener('click', closeAllModals);
