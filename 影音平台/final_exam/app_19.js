import { _supabase } from './supabase_19.js';

// ============================================================
// State & DOM References
// ============================================================
let allCartoons = [];
let allMutiples = [];
let currentCategory = 'all';
let currentSearchQuery = '';
let currentModalCartoonId = null;
let selectedRating = 5;

const RECENT_STORAGE_KEY = 'recent_cartoons_19';
const WATCHLIST_STORAGE_KEY = 'watchlist_cartoons_19';
const MAX_RECENT_ITEMS = 10;

// Main page elements
const cardsContainer = document.querySelector('.card-container-1');
const btnContainer = document.querySelector('.btn-container');
const recentSection = document.querySelector('#recent-section');
const recentContainer = document.querySelector('#recent-container');
const clearRecentBtn = document.querySelector('#clear-recent-btn');

const watchlistModalOverlay = document.querySelector('#watchlist-modal-overlay');
const closeWatchlistModalBtn = document.querySelector('#close-watchlist-modal');
const watchlistModalCount = document.querySelector('#watchlist-modal-count');
const watchlistContainer = document.querySelector('#watchlist-container');
const clearWatchlistBtn = document.querySelector('#clear-watchlist-btn');
const watchlistBadge = document.querySelector('#watchlist-badge');
const navWatchlistLink = document.querySelector('#nav-watchlist-link');
const navAllLink = document.querySelector('#nav-all-link');
const searchBox = document.querySelector('#search-box');
const clearSearchBtn = document.querySelector('#clear-search-btn');
const toastContainer = document.querySelector('#toast-container');

// Detail / Trailer / Reviews modal elements
const modalOverlay = document.querySelector('#modal-overlay');
const closeModalBtn = document.querySelector('#close-modal');
const modalFavBtn = document.querySelector('#modal-fav-btn');
const modalShareBtn = document.querySelector('#modal-share-btn');
const modalCartoonTitle = document.querySelector('#modal-cartoon-title');
const modalCartoonCategory = document.querySelector('#modal-cartoon-category');
const modalAvgRating = document.querySelector('#modal-avg-rating');
const modalCartoonDes = document.querySelector('#modal-cartoon-des');
const modalContent = document.querySelector('#modal-content');

const trailerSection = document.querySelector('#trailer-section');
const trailerTitle = document.querySelector('#trailer-title');
const trailerIframe = document.querySelector('#trailer-iframe');
const closeTrailerBtn = document.querySelector('#close-trailer-btn');

const reviewForm = document.querySelector('#review-form');
const reviewAuthorInput = document.querySelector('#review-author');
const reviewCommentInput = document.querySelector('#review-comment');
const reviewStatus = document.querySelector('#review-status');
const reviewsList = document.querySelector('#reviews-list');
const starPicker = document.querySelector('#star-picker');
const ratingLabel = document.querySelector('#rating-label');

// Admin CRUD modal elements
const openAdminBtn = document.querySelector('#open-admin-btn');
const adminModalOverlay = document.querySelector('#admin-modal-overlay');
const closeAdminModalBtn = document.querySelector('#close-admin-modal');
const adminTabs = document.querySelectorAll('.admin-tab');
const adminTabPanels = document.querySelectorAll('.admin-tab-panel');

const cartoonCrudForm = document.querySelector('#cartoon-crud-form');
const cartoonEditIdInput = document.querySelector('#cartoon-edit-id');
const cartoonTitleInput = document.querySelector('#cartoon-title-input');
const cartoonCategoryInput = document.querySelector('#cartoon-category-input');
const cartoonImgInput = document.querySelector('#cartoon-img-input');
const cartoonDesInput = document.querySelector('#cartoon-des-input');
const cartoonSubmitBtn = document.querySelector('#cartoon-submit-btn');
const cartoonCancelEditBtn = document.querySelector('#cartoon-cancel-edit');
const cartoonCrudStatus = document.querySelector('#cartoon-crud-status');
const adminCartoonList = document.querySelector('#admin-cartoon-list');

const mutipleCrudForm = document.querySelector('#mutiple-crud-form');
const mutipleEditIdInput = document.querySelector('#mutiple-edit-id');
const mutipleCartoonSelect = document.querySelector('#mutiple-cartoon-select');
const mutipleTitleInput = document.querySelector('#mutiple-title-input');
const mutipleImgInput = document.querySelector('#mutiple-img-input');
const mutipleTrailerInput = document.querySelector('#mutiple-trailer-input');
const mutipleSubmitBtn = document.querySelector('#mutiple-submit-btn');
const mutipleCancelEditBtn = document.querySelector('#mutiple-cancel-edit');
const mutipleCrudStatus = document.querySelector('#mutiple-crud-status');
const adminMutipleList = document.querySelector('#admin-mutiple-list');

// ============================================================
// Utilities
// ============================================================
const escapeHtml = (str = '') =>
  String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

const normalizeId = (id) => String(id ?? '').trim();

const setStatus = (el, msg, type = '') => {
  if (!el) return;
  el.textContent = msg;
  el.className = `status-msg ${type}`.trim();
};

const showToast = (message, type = 'info') => {
  if (!toastContainer) return;
  const icon =
    type === 'success'
      ? 'fa-check-circle'
      : type === 'error'
      ? 'fa-exclamation-circle'
      : 'fa-info-circle';
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `<i class="fas ${icon}"></i><span>${escapeHtml(message)}</span>`;
  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.classList.add('fade-out');
    setTimeout(() => toast.remove(), 260);
  }, 2600);
};

const toYouTubeEmbedUrl = (url) => {
  if (!url) return null;
  const trimmed = url.trim();
  const patterns = [
    /(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/|youtube\.com\/shorts\/)([A-Za-z0-9_-]{11})/,
  ];
  for (const regex of patterns) {
    const match = trimmed.match(regex);
    if (match && match[1]) {
      return `https://www.youtube.com/embed/${match[1]}?autoplay=1&rel=0`;
    }
  }
  return null;
};

const renderStarsHtml = (rating) => {
  const count = Math.max(0, Math.min(5, Math.round(Number(rating) || 0)));
  return '★'.repeat(count) + '☆'.repeat(5 - count);
};

// ============================================================
// Supabase Queries
// ============================================================
const getCartoon = async () => {
  try {
    const { data, error } = await _supabase
      .from('cartoon_19')
      .select('*, mutiple_19(*)');
    if (error) throw error;
    return data || [];
  } catch (error) {
    console.error('Error fetching cartoon_19:', error);
    return [];
  }
};

const getMutiple = async (cartoonId) => {
  try {
    const { data, error } = await _supabase
      .from('mutiple_19')
      .select('*')
      .eq('cartoon_id', cartoonId);
    if (error) throw error;
    return data || [];
  } catch (error) {
    console.error('Error fetching mutiple_19:', error);
    return [];
  }
};

const getAllMutiples = async () => {
  try {
    const { data, error } = await _supabase
      .from('mutiple_19')
      .select('*')
      .order('id', { ascending: true });
    if (error) throw error;
    return data || [];
  } catch (error) {
    console.error('Error fetching all mutiple_19:', error);
    return [];
  }
};

const getReviews = async (cartoonId) => {
  const { data, error } = await _supabase
    .from('reviews_19')
    .select('*')
    .eq('cartoon_id', cartoonId)
    .order('created_at', { ascending: false });
  if (error) throw error;
  return data || [];
};

// ============================================================
// Feature 4: Recently Viewed / Continue Watching (localStorage)
// ============================================================
const loadRecentCartoons = () => {
  try {
    const raw = localStorage.getItem(RECENT_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

const saveRecentCartoon = (cartoon) => {
  if (!cartoon) return;
  const list = loadRecentCartoons().filter(
    (item) => normalizeId(item.id) !== normalizeId(cartoon.id)
  );
  list.unshift({
    id: cartoon.id,
    title: cartoon.title,
    img: cartoon.img,
    category: cartoon.category,
    description: cartoon.description || '',
    viewedAt: Date.now(),
  });
  localStorage.setItem(
    RECENT_STORAGE_KEY,
    JSON.stringify(list.slice(0, MAX_RECENT_ITEMS))
  );
  renderRecentSection();
};

const renderRecentSection = () => {
  const recent = loadRecentCartoons();
  if (!recent.length) {
    recentSection.classList.add('hidden');
    recentContainer.innerHTML = '';
    return;
  }

  recentSection.classList.remove('hidden');
  recentContainer.innerHTML = recent
    .map((card) => buildCartoonCardHtml(card, card.description || card.category || '繼續觀看'))
    .join('');

  bindCardEvents(recentContainer);
};

clearRecentBtn.addEventListener('click', () => {
  localStorage.removeItem(RECENT_STORAGE_KEY);
  renderRecentSection();
  showToast('已清除最近瀏覽紀錄');
});

// ============================================================
// Interactive Feature: My Watchlist / Favorites (localStorage)
// ============================================================
const loadWatchlist = () => {
  try {
    const raw = localStorage.getItem(WATCHLIST_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

const isInWatchlist = (cartoonId) =>
  loadWatchlist().some((item) => normalizeId(item.id) === normalizeId(cartoonId));

const syncModalFavBtn = () => {
  if (!modalFavBtn || !currentModalCartoonId) return;
  const saved = isInWatchlist(currentModalCartoonId);
  modalFavBtn.classList.toggle('fav-active', saved);
  modalFavBtn.innerHTML = saved
    ? '<i class="fas fa-heart"></i> 已在片單'
    : '<i class="far fa-heart"></i> 加入片單';
};

const toggleWatchlist = (cartoonOrId) => {
  const targetId = typeof cartoonOrId === 'object' ? cartoonOrId.id : cartoonOrId;
  const cartoon =
    (typeof cartoonOrId === 'object' ? cartoonOrId : null) ||
    allCartoons.find((c) => normalizeId(c.id) === normalizeId(targetId)) ||
    loadWatchlist().find((c) => normalizeId(c.id) === normalizeId(targetId)) ||
    loadRecentCartoons().find((c) => normalizeId(c.id) === normalizeId(targetId));

  if (!cartoon) return;

  const list = loadWatchlist();
  const exists = list.some((item) => normalizeId(item.id) === normalizeId(cartoon.id));

  let updated;
  if (exists) {
    updated = list.filter((item) => normalizeId(item.id) !== normalizeId(cartoon.id));
    showToast(`已從我的片單移除「${cartoon.title}」`);
  } else {
    updated = [
      {
        id: cartoon.id,
        title: cartoon.title,
        img: cartoon.img,
        category: cartoon.category,
        description: cartoon.description || '',
      },
      ...list,
    ];
    showToast(`已將「${cartoon.title}」加入我的片單！`, 'success');
  }

  localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(updated));
  renderWatchlistSection();
  renderRecentSection();
  applyCategoryFilter();
  syncModalFavBtn();
};

const renderWatchlistSection = () => {
  const list = loadWatchlist();
  if (watchlistBadge) watchlistBadge.textContent = String(list.length);
  if (watchlistModalCount) watchlistModalCount.textContent = `${list.length} 部作品`;

  if (!list.length) {
    watchlistContainer.innerHTML =
      '<p class="empty-hint">你的片單還是空的，點擊動畫卡片右上角的愛心就能收藏喔！</p>';
    return;
  }

  watchlistContainer.innerHTML = list
    .map((card) => buildCartoonCardHtml(card, card.description || card.category || '已收藏'))
    .join('');

  bindCardEvents(watchlistContainer);
};

const openWatchlistModal = () => {
  renderWatchlistSection();
  watchlistModalOverlay.classList.add('active');
};

const closeWatchlistModal = () => {
  watchlistModalOverlay.classList.remove('active');
};

if (closeWatchlistModalBtn) {
  closeWatchlistModalBtn.addEventListener('click', closeWatchlistModal);
}
if (watchlistModalOverlay) {
  watchlistModalOverlay.addEventListener('click', (e) => {
    if (e.target === watchlistModalOverlay) closeWatchlistModal();
  });
}

clearWatchlistBtn.addEventListener('click', () => {
  localStorage.removeItem(WATCHLIST_STORAGE_KEY);
  renderWatchlistSection();
  renderRecentSection();
  applyCategoryFilter();
  syncModalFavBtn();
  showToast('已清空我的片單');
});

if (navWatchlistLink) {
  navWatchlistLink.addEventListener('click', (e) => {
    e.preventDefault();
    openWatchlistModal();
  });
}

if (navAllLink) {
  navAllLink.addEventListener('click', (e) => {
    e.preventDefault();
    currentCategory = 'all';
    currentSearchQuery = '';
    if (searchBox) searchBox.value = '';
    if (clearSearchBtn) clearSearchBtn.classList.add('hidden');
    updateActiveFilterBtn();
    applyCategoryFilter();
    cardsContainer.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
}

// ============================================================
// Reusable Card Builder & Events
// ============================================================
const buildCartoonCardHtml = (card, fallbackDes) => {
  const { id, title, img } = card;
  const saved = isInWatchlist(id);
  return `
    <div class="card">
      <button type="button" class="fav-heart-btn ${saved ? 'active' : ''}" data-id="${escapeHtml(id)}" title="${saved ? '移出片單' : '加入片單'}">
        <i class="${saved ? 'fas' : 'far'} fa-heart"></i>
      </button>
      <img src="${escapeHtml(img)}" alt="${escapeHtml(title)}" class="card-img">
      <div class="card-body">
        <h2 class="name">${escapeHtml(title)}</h2>
        <h6 class="des">${escapeHtml(fallbackDes)}</h6>
        <button class="watchlist-btn" data-id="${escapeHtml(id)}">More movie</button>
      </div>
    </div>`;
};

const bindCardEvents = (containerEl) => {
  containerEl.querySelectorAll('.watchlist-btn').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      if (watchlistModalOverlay.classList.contains('active')) {
        closeWatchlistModal();
      }
      openCartoonModal(e.currentTarget.dataset.id);
    });
  });

  containerEl.querySelectorAll('.fav-heart-btn').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleWatchlist(e.currentTarget.dataset.id);
    });
  });
};

// ============================================================
// Main Cards, Live Search & Category Filter
// ============================================================
const displayCards = (cards) => {
  if (!cards.length) {
    cardsContainer.innerHTML = currentSearchQuery
      ? `<p class="empty-hint">找不到符合「${escapeHtml(currentSearchQuery)}」的動畫，換個關鍵字試試看吧！</p>`
      : '<p class="empty-hint">目前此分類沒有動畫資料。</p>';
    return;
  }

  cardsContainer.innerHTML = cards
    .map((card) =>
      buildCartoonCardHtml(
        card,
        card.description || card.category || '點擊查看更多季數與預告片'
      )
    )
    .join('');

  bindCardEvents(cardsContainer);
};

const updateActiveFilterBtn = () => {
  btnContainer.querySelectorAll('.filter-btn').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.id === currentCategory);
  });
};

const displayMenuButtons = (cards) => {
  const uniqueCategories = [...new Set(cards.map((item) => item.category).filter(Boolean))];
  const allCount = cards.length;

  const subButtonsHtml = uniqueCategories
    .map((category) => {
      const count = cards.filter((item) => item.category === category).length;
      return `<button type="button" class="filter-btn dropdown-item ${category === currentCategory ? 'active' : ''}" data-id="${escapeHtml(category)}"><span>${escapeHtml(category)}</span><span class="filter-count">${count}</span></button>`;
    })
    .join('\n');

  btnContainer.innerHTML = `
    <div class="category-dropdown">
      <button type="button" class="filter-btn dropdown-trigger ${currentCategory === 'all' ? 'active' : ''}" data-id="all">
        <span>All</span>
        <span class="filter-count">${allCount}</span>
        <i class="fas fa-chevron-down dropdown-arrow"></i>
      </button>
      <div class="category-dropdown-menu">
        ${subButtonsHtml}
      </div>
    </div>
  `;

  btnContainer.querySelectorAll('.filter-btn').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      currentCategory = e.currentTarget.dataset.id;
      updateActiveFilterBtn();
      applyCategoryFilter();
      cardsContainer.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  });
};

const applyCategoryFilter = () => {
  const q = currentSearchQuery.trim().toLowerCase();
  const filtered = allCartoons.filter((item) => {
    const matchCategory =
      currentCategory === 'all' || item.category === currentCategory;
    if (!matchCategory) return false;
    if (!q) return true;
    return (
      String(item.title || '').toLowerCase().includes(q) ||
      String(item.category || '').toLowerCase().includes(q) ||
      String(item.description || '').toLowerCase().includes(q)
    );
  });
  displayCards(filtered);
};

if (searchBox) {
  searchBox.addEventListener('input', (e) => {
    currentSearchQuery = e.target.value;
    if (clearSearchBtn) {
      clearSearchBtn.classList.toggle('hidden', !currentSearchQuery.trim());
    }
    applyCategoryFilter();
  });
}

if (clearSearchBtn) {
  clearSearchBtn.addEventListener('click', () => {
    currentSearchQuery = '';
    if (searchBox) {
      searchBox.value = '';
      searchBox.focus();
    }
    clearSearchBtn.classList.add('hidden');
    applyCategoryFilter();
  });
}

const refreshMainData = async () => {
  allCartoons = await getCartoon();
  displayMenuButtons(allCartoons);
  applyCategoryFilter();
};

// ============================================================
// Feature 1 & 3: Detail Modal, Trailer Player & Reviews/Ratings
// ============================================================
const stopTrailer = () => {
  trailerIframe.src = '';
  trailerSection.classList.add('hidden');
};

const playTrailer = (title, trailerUrl) => {
  const embedUrl = toYouTubeEmbedUrl(trailerUrl);
  if (!embedUrl) {
    showToast('此作品尚未設定預告片，可至右上角「管理影片」新增！', 'error');
    return;
  }
  trailerTitle.innerHTML = `<i class="fas fa-play-circle"></i> 正在播放：${escapeHtml(title)}`;
  trailerIframe.src = embedUrl;
  trailerSection.classList.remove('hidden');
  trailerSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
};

closeTrailerBtn.addEventListener('click', stopTrailer);

if (modalFavBtn) {
  modalFavBtn.addEventListener('click', () => {
    if (currentModalCartoonId) toggleWatchlist(currentModalCartoonId);
  });
}

if (modalShareBtn) {
  modalShareBtn.addEventListener('click', async () => {
    if (!currentModalCartoonId) return;
    const shareUrl = `${window.location.origin}${window.location.pathname}?cartoon=${encodeURIComponent(
      normalizeId(currentModalCartoonId)
    )}`;
    try {
      await navigator.clipboard.writeText(shareUrl);
      showToast('已複製動畫分享連結！', 'success');
    } catch {
      showToast(`分享連結：${shareUrl}`);
    }
  });
}

const closeDetailModal = () => {
  stopTrailer();
  modalOverlay.classList.remove('active');
  currentModalCartoonId = null;
};

closeModalBtn.addEventListener('click', closeDetailModal);
modalOverlay.addEventListener('click', (e) => {
  if (e.target === modalOverlay) closeDetailModal();
});

const renderReviewsSection = async (cartoonId) => {
  reviewsList.innerHTML = '<p class="empty-hint">載入評論中...</p>';
  modalAvgRating.textContent = '';

  try {
    const reviews = await getReviews(cartoonId);

    if (!reviews.length) {
      modalAvgRating.textContent = '尚無評分';
      reviewsList.innerHTML = '<p class="empty-hint">還沒有觀眾評論，搶先留下第一則心得吧！</p>';
      return;
    }

    const avg =
      reviews.reduce((sum, r) => sum + Number(r.rating || 0), 0) / reviews.length;
    modalAvgRating.textContent = `★ ${avg.toFixed(1)} (${reviews.length} 則評論)`;

    reviewsList.innerHTML = reviews
      .map((rev) => {
        const dateStr = rev.created_at
          ? new Date(rev.created_at).toLocaleString('zh-TW', {
              year: 'numeric',
              month: '2-digit',
              day: '2-digit',
              hour: '2-digit',
              minute: '2-digit',
            })
          : '';
        return `
        <div class="review-card">
          <div class="review-card-top">
            <div>
              <span class="review-author">${escapeHtml(rev.author || '匿名觀眾')}</span>
              <span class="review-stars">${renderStarsHtml(rev.rating)}</span>
            </div>
            <div>
              <span class="review-date">${escapeHtml(dateStr)}</span>
              <button type="button" class="danger-btn delete-review-btn" data-id="${escapeHtml(rev.id)}">刪除</button>
            </div>
          </div>
          <p class="review-text">${escapeHtml(rev.comment)}</p>
        </div>`;
      })
      .join('');

    reviewsList.querySelectorAll('.delete-review-btn').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        const reviewId = e.currentTarget.dataset.id;
        const { error } = await _supabase
          .from('reviews_19')
          .delete()
          .eq('id', reviewId);
        if (error) {
          setStatus(reviewStatus, `刪除失敗：${error.message}`, 'error');
        } else {
          setStatus(reviewStatus, '已刪除評論', 'success');
          renderReviewsSection(cartoonId);
        }
      });
    });
  } catch (error) {
    console.error('Error loading reviews:', error);
    modalAvgRating.textContent = '';
    reviewsList.innerHTML =
      '<p class="empty-hint">尚未在 Supabase 建立 <code>reviews_19</code> 資料表，請先到 Supabase SQL Editor 執行 <code>supabase_upgrade.sql</code>。</p>';
  }
};

const openCartoonModal = async (cartoonId) => {
  const cartoon =
    allCartoons.find((c) => normalizeId(c.id) === normalizeId(cartoonId)) ||
    loadRecentCartoons().find((c) => normalizeId(c.id) === normalizeId(cartoonId));

  const targetId = cartoon ? cartoon.id : cartoonId;
  currentModalCartoonId = targetId;

  if (cartoon) {
    saveRecentCartoon(cartoon);
    modalCartoonTitle.textContent = cartoon.title || '動畫詳情';
    modalCartoonCategory.textContent = cartoon.category || '未分類';
    modalCartoonDes.textContent =
      cartoon.description || '點擊下方季數或劇場版卡片，即可直接觀看預告片，也歡迎在下方留下星等與評論！';
  } else {
    modalCartoonTitle.textContent = '動畫詳情';
    modalCartoonCategory.textContent = '';
    modalCartoonDes.textContent = '';
  }

  stopTrailer();
  syncModalFavBtn();
  setStatus(reviewStatus, '');
  modalContent.innerHTML = '<p class="empty-hint">載入相關作品中...</p>';
  modalOverlay.classList.add('active');

  const mutiples = await getMutiple(targetId);

  if (!mutiples.length) {
    modalContent.innerHTML =
      '<p class="empty-hint">目前尚無相關季數或劇場版資料，可透過右上角「管理影片」新增。</p>';
  } else {
    modalContent.innerHTML = mutiples
      .map((item) => {
        const hasTrailer = Boolean(toYouTubeEmbedUrl(item.trailer_url));
        return `
        <div class="card modal-season-card" data-title="${escapeHtml(item.title)}" data-trailer="${escapeHtml(item.trailer_url || '')}">
          <img src="${escapeHtml(item.img)}" alt="${escapeHtml(item.title)}" class="card-img">
          <div class="card-body">
            <h2 class="name">${escapeHtml(item.title)}</h2>
            <button type="button" class="trailer-play-btn ${hasTrailer ? '' : 'disabled'}">
              <i class="fas fa-play"></i> ${hasTrailer ? '播放預告片' : '尚無預告片'}
            </button>
          </div>
        </div>`;
      })
      .join('');

    modalContent.querySelectorAll('.modal-season-card').forEach((cardEl) => {
      cardEl.addEventListener('click', () => {
        playTrailer(cardEl.dataset.title, cardEl.dataset.trailer);
      });
    });
  }

  renderReviewsSection(targetId);
};

// Interactive star rating picker
const updateStarPickerUI = (rating) => {
  selectedRating = rating;
  starPicker.querySelectorAll('i').forEach((star) => {
    const val = Number(star.dataset.rating);
    star.classList.toggle('active', val <= rating);
  });
  ratingLabel.textContent = `${rating} 分`;
};

starPicker.querySelectorAll('i').forEach((star) => {
  star.addEventListener('click', () => {
    updateStarPickerUI(Number(star.dataset.rating));
  });
});

reviewForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!currentModalCartoonId) return;

  const author = reviewAuthorInput.value.trim() || '匿名觀眾';
  const comment = reviewCommentInput.value.trim();
  if (!comment) return;

  setStatus(reviewStatus, '送出評論中...');
  try {
    const { error } = await _supabase.from('reviews_19').insert([
      {
        cartoon_id: currentModalCartoonId,
        author,
        rating: selectedRating,
        comment,
      },
    ]);
    if (error) throw error;

    reviewCommentInput.value = '';
    updateStarPickerUI(5);
    setStatus(reviewStatus, '評論送出成功！', 'success');
    await renderReviewsSection(currentModalCartoonId);
  } catch (error) {
    console.error('Insert review error:', error);
    setStatus(
      reviewStatus,
      `送出失敗：${error.message}（請確認已執行 supabase_upgrade.sql）`,
      'error'
    );
  }
});

// ============================================================
// Feature 2: Admin CRUD Modal (cartoon_19 & mutiple_19)
// ============================================================
const openAdminModal = async () => {
  adminModalOverlay.classList.add('active');
  setStatus(cartoonCrudStatus, '');
  setStatus(mutipleCrudStatus, '');
  await refreshAdminLists();
};

const closeAdminModal = () => {
  adminModalOverlay.classList.remove('active');
};

openAdminBtn.addEventListener('click', openAdminModal);
closeAdminModalBtn.addEventListener('click', closeAdminModal);
adminModalOverlay.addEventListener('click', (e) => {
  if (e.target === adminModalOverlay) closeAdminModal();
});

adminTabs.forEach((tab) => {
  tab.addEventListener('click', () => {
    const target = tab.dataset.tab;
    adminTabs.forEach((t) => t.classList.toggle('active', t === tab));
    adminTabPanels.forEach((panel) => {
      panel.classList.toggle('active', panel.id === `admin-tab-${target}`);
    });
  });
});

const resetCartoonForm = () => {
  cartoonEditIdInput.value = '';
  cartoonCrudForm.reset();
  cartoonSubmitBtn.textContent = '新增動畫';
  cartoonCancelEditBtn.classList.add('hidden');
};

const resetMutipleForm = () => {
  mutipleEditIdInput.value = '';
  mutipleTitleInput.value = '';
  mutipleImgInput.value = '';
  mutipleTrailerInput.value = '';
  mutipleSubmitBtn.textContent = '新增季數 / 劇場版';
  mutipleCancelEditBtn.classList.add('hidden');
};

cartoonCancelEditBtn.addEventListener('click', resetCartoonForm);
mutipleCancelEditBtn.addEventListener('click', resetMutipleForm);

const refreshAdminLists = async () => {
  await refreshMainData();
  allMutiples = await getAllMutiples();

  // Populate parent cartoon dropdown for mutiple_19
  const prevSelected = mutipleCartoonSelect.value;
  mutipleCartoonSelect.innerHTML = allCartoons.length
    ? allCartoons
        .map(
          (c) =>
            `<option value="${escapeHtml(c.id)}">${escapeHtml(c.title)} (${escapeHtml(c.category || '未分類')})</option>`
        )
        .join('')
    : '<option value="">請先新增動畫主檔</option>';
  if (prevSelected) mutipleCartoonSelect.value = prevSelected;

  // Render cartoon_19 list
  if (!allCartoons.length) {
    adminCartoonList.innerHTML = '<p class="empty-hint">目前沒有動畫資料。</p>';
  } else {
    adminCartoonList.innerHTML = allCartoons
      .map(
        (c) => `
        <div class="admin-row">
          <div class="admin-row-info">
            <img src="${escapeHtml(c.img)}" alt="" class="admin-thumb" />
            <div class="admin-row-text">
              <div class="admin-row-title">${escapeHtml(c.title)}</div>
              <div class="admin-row-meta">分類：${escapeHtml(c.category || '未分類')}${c.description ? ` ｜ ${escapeHtml(c.description)}` : ''}</div>
            </div>
          </div>
          <div class="admin-row-btns">
            <button type="button" class="secondary-btn edit-cartoon-btn" data-id="${escapeHtml(c.id)}">編輯</button>
            <button type="button" class="danger-btn delete-cartoon-btn" data-id="${escapeHtml(c.id)}">刪除</button>
          </div>
        </div>`
      )
      .join('');

    adminCartoonList.querySelectorAll('.edit-cartoon-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = allCartoons.find(
          (c) => normalizeId(c.id) === normalizeId(btn.dataset.id)
        );
        if (!target) return;
        cartoonEditIdInput.value = target.id;
        cartoonTitleInput.value = target.title || '';
        cartoonCategoryInput.value = target.category || '';
        cartoonImgInput.value = target.img || '';
        cartoonDesInput.value = target.description || '';
        cartoonSubmitBtn.textContent = '儲存修改';
        cartoonCancelEditBtn.classList.remove('hidden');
      });
    });

    adminCartoonList.querySelectorAll('.delete-cartoon-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const target = allCartoons.find(
          (c) => normalizeId(c.id) === normalizeId(btn.dataset.id)
        );
        if (!target || !confirm(`確定要刪除「${target.title}」嗎？`)) return;
        setStatus(cartoonCrudStatus, '刪除中...');
        const { error } = await _supabase
          .from('cartoon_19')
          .delete()
          .eq('id', target.id);
        if (error) {
          setStatus(cartoonCrudStatus, `刪除失敗：${error.message}`, 'error');
        } else {
          setStatus(cartoonCrudStatus, `已刪除「${target.title}」`, 'success');
          if (normalizeId(cartoonEditIdInput.value) === normalizeId(target.id)) {
            resetCartoonForm();
          }
          await refreshAdminLists();
        }
      });
    });
  }

  // Render mutiple_19 list
  if (!allMutiples.length) {
    adminMutipleList.innerHTML = '<p class="empty-hint">目前沒有季數／劇場版資料。</p>';
  } else {
    adminMutipleList.innerHTML = allMutiples
      .map((m) => {
        const parent = allCartoons.find(
          (c) => normalizeId(c.id) === normalizeId(m.cartoon_id)
        );
        const hasTrailer = Boolean(toYouTubeEmbedUrl(m.trailer_url));
        return `
        <div class="admin-row">
          <div class="admin-row-info">
            <img src="${escapeHtml(m.img)}" alt="" class="admin-thumb" />
            <div class="admin-row-text">
              <div class="admin-row-title">${escapeHtml(m.title)}</div>
              <div class="admin-row-meta">所屬動畫：${escapeHtml(parent?.title || '未關聯')} ｜ ${hasTrailer ? '✅ 已設定預告片' : '⚪ 未設定預告片'}</div>
            </div>
          </div>
          <div class="admin-row-btns">
            <button type="button" class="secondary-btn edit-mutiple-btn" data-id="${escapeHtml(m.id)}">編輯</button>
            <button type="button" class="danger-btn delete-mutiple-btn" data-id="${escapeHtml(m.id)}">刪除</button>
          </div>
        </div>`;
      })
      .join('');

    adminMutipleList.querySelectorAll('.edit-mutiple-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = allMutiples.find(
          (m) => String(m.id) === String(btn.dataset.id)
        );
        if (!target) return;
        mutipleEditIdInput.value = target.id;
        if (target.cartoon_id) mutipleCartoonSelect.value = target.cartoon_id;
        mutipleTitleInput.value = target.title || '';
        mutipleImgInput.value = target.img || '';
        mutipleTrailerInput.value = target.trailer_url || '';
        mutipleSubmitBtn.textContent = '儲存修改';
        mutipleCancelEditBtn.classList.remove('hidden');
      });
    });

    adminMutipleList.querySelectorAll('.delete-mutiple-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const target = allMutiples.find(
          (m) => String(m.id) === String(btn.dataset.id)
        );
        if (!target || !confirm(`確定要刪除「${target.title}」嗎？`)) return;
        setStatus(mutipleCrudStatus, '刪除中...');
        const { error } = await _supabase
          .from('mutiple_19')
          .delete()
          .eq('id', target.id);
        if (error) {
          setStatus(mutipleCrudStatus, `刪除失敗：${error.message}`, 'error');
        } else {
          setStatus(mutipleCrudStatus, `已刪除「${target.title}」`, 'success');
          if (String(mutipleEditIdInput.value) === String(target.id)) {
            resetMutipleForm();
          }
          await refreshAdminLists();
        }
      });
    });
  }
};

// Cartoon Create / Update
cartoonCrudForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const editId = cartoonEditIdInput.value;
  const payload = {
    title: cartoonTitleInput.value.trim(),
    category: cartoonCategoryInput.value.trim(),
    img: cartoonImgInput.value.trim(),
    description: cartoonDesInput.value.trim() || null,
  };

  setStatus(cartoonCrudStatus, editId ? '更新中...' : '新增中...');

  const executeWrite = async (dataToWrite) => {
    if (editId) {
      return _supabase.from('cartoon_19').update(dataToWrite).eq('id', editId);
    }
    const newId =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `c_${Date.now()}`;
    return _supabase
      .from('cartoon_19')
      .insert([{ id: newId, ...dataToWrite }]);
  };

  let { error } = await executeWrite(payload);

  // Fallback if `description` column hasn't been added yet
  if (error && /description/i.test(error.message)) {
    const { description, ...fallbackPayload } = payload;
    ({ error } = await executeWrite(fallbackPayload));
  }

  if (error) {
    setStatus(cartoonCrudStatus, `操作失敗：${error.message}`, 'error');
    return;
  }

  setStatus(
    cartoonCrudStatus,
    editId ? '動畫已更新！' : '動畫新增成功！',
    'success'
  );
  resetCartoonForm();
  await refreshAdminLists();
});

// Mutiple Create / Update
mutipleCrudForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const editId = mutipleEditIdInput.value;
  const payload = {
    cartoon_id: mutipleCartoonSelect.value,
    title: mutipleTitleInput.value.trim(),
    img: mutipleImgInput.value.trim(),
    trailer_url: mutipleTrailerInput.value.trim() || null,
  };

  if (!payload.cartoon_id) {
    setStatus(mutipleCrudStatus, '請先選擇所屬動畫', 'error');
    return;
  }

  setStatus(mutipleCrudStatus, editId ? '更新中...' : '新增中...');

  const executeWrite = async (dataToWrite) => {
    if (editId) {
      return _supabase.from('mutiple_19').update(dataToWrite).eq('id', editId);
    }
    return _supabase.from('mutiple_19').insert([dataToWrite]);
  };

  let { error } = await executeWrite(payload);

  // Fallback if `trailer_url` column hasn't been added yet
  if (error && /trailer_url/i.test(error.message)) {
    const { trailer_url, ...fallbackPayload } = payload;
    ({ error } = await executeWrite(fallbackPayload));
  }

  if (error) {
    setStatus(mutipleCrudStatus, `操作失敗：${error.message}`, 'error');
    return;
  }

  setStatus(
    mutipleCrudStatus,
    editId ? '季數／預告片已更新！' : '季數／預告片新增成功！',
    'success'
  );
  resetMutipleForm();
  await refreshAdminLists();
});

// Keyboard shortcuts: Escape closes modals, Left/Right switches carousel
let carouselPrevHandler = null;
let carouselNextHandler = null;

document.addEventListener('keydown', (e) => {
  const isModalOpen =
    modalOverlay.classList.contains('active') ||
    adminModalOverlay.classList.contains('active') ||
    watchlistModalOverlay.classList.contains('active');
  const isTyping = ['INPUT', 'TEXTAREA', 'SELECT'].includes(
    document.activeElement?.tagName
  );

  if (e.key === 'Escape') {
    if (modalOverlay.classList.contains('active')) closeDetailModal();
    if (adminModalOverlay.classList.contains('active')) closeAdminModal();
    if (watchlistModalOverlay.classList.contains('active')) closeWatchlistModal();
    return;
  }

  if (!isModalOpen && !isTyping) {
    if (e.key === 'ArrowLeft' && carouselPrevHandler) carouselPrevHandler();
    if (e.key === 'ArrowRight' && carouselNextHandler) carouselNextHandler();
  }
});

// ============================================================
// Init
// ============================================================
document.addEventListener('DOMContentLoaded', async () => {
  initCarousel();
  renderWatchlistSection();
  renderRecentSection();
  await refreshMainData();

  // Auto-open shared cartoon from URL (?cartoon=ID)
  const sharedCartoonId = new URLSearchParams(window.location.search).get('cartoon');
  if (sharedCartoonId) {
    openCartoonModal(sharedCartoonId);
  }
});

// ============================================================
// Disney Carousel (Fixed DOM nodes, Prev/Next, Dots, Hover Pause)
// ============================================================
const initCarousel = () => {
  const carouselContainer = document.querySelector('#carousel-container');
  const carousel = document.querySelector('.carousel');
  const prevBtn = document.querySelector('#carousel-prev');
  const nextBtn = document.querySelector('#carousel-next');
  const dotsContainer = document.querySelector('#carousel-dots');

  if (!carousel || typeof movies === 'undefined' || !movies.length) return;

  let currentIndex = 0;
  let autoPlayTimer = null;
  const slides = [];

  carousel.innerHTML = '';
  if (dotsContainer) dotsContainer.innerHTML = '';

  movies.forEach((movie, idx) => {
    const slide = document.createElement('div');
    slide.className = 'slider';

    const content = document.createElement('div');
    content.className = 'slide-content';

    const h1 = document.createElement('h1');
    h1.className = 'movie-title';
    h1.textContent = movie.name;

    const p = document.createElement('p');
    p.className = 'movie-des';
    p.textContent = movie.des;

    const ctaBtn = document.createElement('button');
    ctaBtn.type = 'button';
    ctaBtn.className = 'slide-cta-btn';
    ctaBtn.innerHTML = '<i class="fas fa-play"></i> 立即查看';
    ctaBtn.addEventListener('click', () => {
      const matched = allCartoons.find(
        (c) =>
          movie.name.includes(c.title) ||
          String(c.title || '').includes(movie.name.split(' ')[0])
      );
      if (matched) {
        openCartoonModal(matched.id);
      } else {
        showToast(`正在搜尋「${movie.name}」...`);
        if (searchBox) {
          searchBox.value = movie.name.split(' ')[0];
          currentSearchQuery = searchBox.value;
          if (clearSearchBtn) clearSearchBtn.classList.remove('hidden');
          applyCategoryFilter();
          cardsContainer.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      }
    });

    const imgElement = document.createElement('img');
    imgElement.src = movie.image;
    imgElement.alt = movie.name;

    content.appendChild(h1);
    content.appendChild(p);
    content.appendChild(ctaBtn);
    slide.appendChild(content);
    slide.appendChild(imgElement);
    carousel.appendChild(slide);
    slides.push(slide);

    if (dotsContainer) {
      const dot = document.createElement('button');
      dot.type = 'button';
      dot.className = `carousel-dot ${idx === 0 ? 'active' : ''}`;
      dot.setAttribute('aria-label', `切換到第 ${idx + 1} 張`);
      dot.addEventListener('click', () => {
        goToSlide(idx);
        restartAutoPlay();
      });
      dotsContainer.appendChild(dot);
    }
  });

  const updateSlidePosition = () => {
    if (!slides.length) return;
    slides[0].style.marginLeft = `calc(-${100 * currentIndex}% - ${30 * currentIndex}px)`;
    if (dotsContainer) {
      dotsContainer.querySelectorAll('.carousel-dot').forEach((dot, idx) => {
        dot.classList.toggle('active', idx === currentIndex);
      });
    }
  };

  const goToSlide = (index) => {
    currentIndex = (index + slides.length) % slides.length;
    updateSlidePosition();
  };

  const startAutoPlay = () => {
    stopAutoPlay();
    autoPlayTimer = setInterval(() => {
      goToSlide(currentIndex + 1);
    }, 4000);
  };

  const stopAutoPlay = () => {
    if (autoPlayTimer) {
      clearInterval(autoPlayTimer);
      autoPlayTimer = null;
    }
  };

  const restartAutoPlay = () => {
    startAutoPlay();
  };

  carouselPrevHandler = () => {
    goToSlide(currentIndex - 1);
    restartAutoPlay();
  };
  carouselNextHandler = () => {
    goToSlide(currentIndex + 1);
    restartAutoPlay();
  };

  if (prevBtn) prevBtn.addEventListener('click', carouselPrevHandler);
  if (nextBtn) nextBtn.addEventListener('click', carouselNextHandler);

  if (carouselContainer) {
    carouselContainer.addEventListener('mouseenter', stopAutoPlay);
    carouselContainer.addEventListener('mouseleave', startAutoPlay);
  }

  updateSlidePosition();
  startAutoPlay();
};

// Video cards
document.querySelectorAll('.video-card').forEach((item) => {
  item.addEventListener('mouseover', () => {
    const video = item.children[1];
    if (video) video.play().catch(() => {});
  });
  item.addEventListener('mouseleave', () => {
    const video = item.children[1];
    if (video) video.pause();
  });
});

// Cards horizontal sliders (works for all .movies-list sections)
document.querySelectorAll('.movies-list').forEach((section) => {
  const container = section.querySelector('.card-container, .card-container-1');
  const preBtn = section.querySelector('.pre-btn');
  const nxtBtn = section.querySelector('.nxt-btn');
  if (!container || !preBtn || !nxtBtn) return;

  nxtBtn.addEventListener('click', () => {
    const containerWidth = container.getBoundingClientRect().width;
    container.scrollLeft += containerWidth - 200;
  });

  preBtn.addEventListener('click', () => {
    const containerWidth = container.getBoundingClientRect().width;
    container.scrollLeft -= containerWidth - 200;
  });
});
