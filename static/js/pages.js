/* Page-specific controllers for all 16 KRANTI BEEJ customer pages */
(function () {
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  async function apiJson(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
    return data;
  }

  /* ======================== 1. HOME PAGE ======================== */
  async function initHome() {
    const hi = window.getLang() === "hi";
    try {
      const [cats, offers, trendRes, bestRes, banners, shop] = await Promise.all([
        apiJson("/api/categories"),
        apiJson("/api/offers"),
        apiJson("/api/products?trending=true"),
        apiJson("/api/products?bestseller=true"),
        apiJson("/api/banners"),
        apiJson("/api/shop-info"),
      ]);

      // Announcement & Hero Banner from Admin-managed DB
      const annEl = document.getElementById("announcementText");
      if (annEl && shop) {
        annEl.textContent = hi ? (shop.announcement_hi || shop.announcement_en) : (shop.announcement_en || "");
      }
      const hero = banners.find((b) => b.placement === "hero") || banners[0];
      if (hero) {
        const img = document.getElementById("heroBannerImg");
        const title = document.getElementById("heroBannerTitle");
        const sub = document.getElementById("heroBannerSubtitle");
        if (img && hero.image && hero.image !== "/static/images/hero-farmer.jpg") img.src = window.KB.optImg(hero.image, false);
        if (title) title.textContent = hi ? (hero.title_hi || hero.title_en) : hero.title_en;
        if (sub) sub.textContent = hi ? (hero.subtitle_hi || hero.subtitle_en) : hero.subtitle_en;
      }

      // Circular Categories (ultra-fast 180x180 WebP thumbs with explicit dimensions)
      const catEl = document.getElementById("homeCategoryCircles");
      if (catEl) {
        catEl.innerHTML = cats
          .map(
            (c) => `
            <a class="cat-circle-item" href="/shop?category=${encodeURIComponent(c.slug)}">
              <div class="cat-circle-thumb"><img src="${esc(window.KB.optImg(c.image, true))}" alt="${esc(c.name_en)}" width="88" height="88" loading="lazy" decoding="async" /></div>
              <div class="cat-circle-name">${esc(hi ? c.name_hi : c.name_en)}</div>
              <div class="cat-circle-hi">${esc(hi ? c.name_en : c.name_hi)}</div>
            </a>`
          )
          .join("");
      }

      // Offers
      const offEl = document.getElementById("homeOffersGrid");
      if (offEl) {
        if (offers.length) {
          offEl.innerHTML = offers
            .slice(0, 3)
            .map(
              (o) => `
              <article class="offer-card">
                <span class="offer-badge">${esc(o.badge)}</span>
                <h3>${esc(hi ? (o.title_hi || o.title_en) : o.title_en)}</h3>
                <p>${esc(hi ? (o.subtitle_hi || o.subtitle_en) : o.subtitle_en)}</p>
                <a class="btn btn-outline btn-sm" href="${o.category_slug ? `/shop?category=${encodeURIComponent(o.category_slug)}` : "/shop"}">
                  ${hi ? "उत्पाद देखें" : "Explore"} →
                </a>
              </article>`
            )
            .join("");
        } else {
          offEl.innerHTML = `
            <div class="card" style="grid-column:1/-1;text-align:center;padding:34px 20px;">
              <p style="margin:0 0 8px;font-weight:600;color:var(--forest-950);">${hi ? "वर्तमान में कोई मौसमी ऑफ़र प्रकाशित नहीं है।" : "No seasonal offers or store notices published yet."}</p>
              <p style="margin:0 0 14px;font-size:0.88rem;color:var(--ink-500);">${hi ? "ताज़ा उपलब्धता के लिए 9009397520 पर संपर्क करें।" : "Contact Kranti E Fasal Krishi Seva Kendra at 9009397520 for current seasonal updates."}</p>
              <a class="btn btn-whatsapp btn-sm" href="${window.KB.whatsappUrl("Namaste KRANTI BEEJ, please share current seasonal offers and availability.")}" target="_blank" rel="noopener">💬 ${hi ? "व्हाट्सएप पर पूछें" : "Enquire on WhatsApp"}</a>
            </div>`;
        }
      }

      // Trending & Bestselling
      const emptyProdHtml = `
        <div class="card" style="grid-column:1/-1;text-align:center;padding:38px 20px;">
          <p style="margin:0 0 8px;font-weight:600;color:var(--forest-950);">${hi ? "उत्पाद सूची शीघ्र ही अपडेट की जाएगी।" : "Products are currently being updated."}</p>
          <p style="margin:0 0 16px;font-size:0.88rem;color:var(--ink-500);">${hi ? "वर्तमान बीज, खाद और कृषि सामग्री की जानकारी के लिए संपर्क करें: 9009397520" : "For current seeds, fertilizers, and agricultural supplies, contact 9009397520."}</p>
          <a class="btn btn-whatsapp btn-sm" href="${window.KB.whatsappUrl("Namaste KRANTI BEEJ, please share available agricultural products.")}" target="_blank" rel="noopener">💬 ${hi ? "व्हाट्सएप पूछताछ" : "WhatsApp Enquiry"}</a>
        </div>`;
      const trendEl = document.getElementById("homeTrendingGrid");
      if (trendEl) {
        trendEl.innerHTML = trendRes.items.length
          ? trendRes.items.slice(0, 4).map((p) => window.KB.renderProductCard(p)).join("")
          : emptyProdHtml;
      }
      const bestEl = document.getElementById("homeBestsellerGrid");
      if (bestEl) {
        bestEl.innerHTML = bestRes.items.length
          ? bestRes.items.slice(0, 4).map((p) => window.KB.renderProductCard(p)).join("")
          : emptyProdHtml;
      }
    } catch (err) {
      console.error("Home load error:", err);
    }

    // Live Weather & Verified Store Reviews
    loadWeatherWidget();
    loadReviewsSection({
      productId: null,
      gridId: "homeReviewsGrid",
      summaryId: "homeReviewSummary",
      toggleBtnId: "toggleStoreReviewBtn",
      formId: "storeReviewForm",
      ratingId: "srRating",
      titleId: "srTitle",
      commentId: "srComment",
      feedbackId: "storeReviewFeedback",
    });

    // Newsletter
    const nf = document.getElementById("newsletterForm");
    if (nf && !nf.dataset.bound) {
      nf.dataset.bound = "1";
      nf.addEventListener("submit", async (e) => {
        e.preventDefault();
        const val = document.getElementById("newsletterInput").value.trim();
        if (!val) return;
        try {
          await apiJson("/api/newsletter", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email_or_phone: val }),
          });
          window.KB.toast(window.getLang() === "hi" ? "अलर्ट के लिए पंजीकरण सफल!" : "Subscribed for seasonal crop alerts!");
          nf.reset();
        } catch (err) {
          window.KB.toast(err.message);
        }
      });
    }
  }

  async function loadWeatherWidget() {
    const tempEl = document.getElementById("weatherTemp");
    const condEl = document.getElementById("weatherCond");
    const statsEl = document.getElementById("weatherStats");
    const alertEl = document.getElementById("weatherAlertBox");
    if (!tempEl) return;
    const hi = window.getLang() === "hi";
    try {
      const w = await apiJson("/api/weather");
      if (!w.available) {
        tempEl.textContent = "N/A";
        condEl.textContent = hi ? w.message_hi : w.message_en;
        statsEl.innerHTML = `<span class="weather-stat-pill">${esc(w.location)}</span>`;
        alertEl.innerHTML = `<p class="weather-alert-title">${hi ? "लाइव मौसम उपलब्ध नहीं" : "Live Weather Unavailable"}</p><p class="weather-alert-desc">${esc(hi ? w.message_hi : w.message_en)}</p>`;
        return;
      }
      tempEl.textContent = `${w.temperature_c}°C`;
      condEl.textContent = `${hi ? w.condition_hi : w.condition_en} • ${w.location} (${w.source})`;
      statsEl.innerHTML = `
        <span class="weather-stat-pill">💧 ${hi ? "बारिश संभावना" : "Rain"}: ${w.rain_probability_percent}% (${w.rain_mm_today} mm)</span>
        <span class="weather-stat-pill">💨 ${hi ? "हवा" : "Wind"}: ${w.wind_kmh} km/h</span>
        <span class="weather-stat-pill">🌡️ ${hi ? "नमी" : "Humidity"}: ${w.humidity_percent}%</span>
      `;
      const topAlert = (w.alerts && w.alerts[0]) || null;
      if (topAlert) {
        alertEl.innerHTML = `
          <p class="weather-alert-title">🌾 ${esc(hi ? topAlert.title_hi : topAlert.title_en)}</p>
          <p class="weather-alert-desc">${esc(hi ? topAlert.detail_hi : topAlert.detail_en)}</p>
        `;
      }
    } catch {
      tempEl.textContent = "N/A";
      condEl.textContent = "Live weather service currently unreachable.";
    }
  }

  /* ======================== 2. SHOP PAGE ======================== */
  async function initShop() {
    const params = new URLSearchParams(window.location.search);
    const searchEl = document.getElementById("filterSearch");
    const catEl = document.getElementById("filterCategory");
    const brandEl = document.getElementById("filterBrand");
    const availEl = document.getElementById("filterAvailability");
    const minEl = document.getElementById("filterMinPrice");
    const maxEl = document.getElementById("filterMaxPrice");
    const sortEl = document.getElementById("filterSort");

    const cats = await apiJson("/api/categories");
    catEl.innerHTML =
      `<option value="">All Categories</option>` +
      cats.map((c) => `<option value="${esc(c.slug)}">${esc(c.name_en)} (${esc(c.name_hi)})</option>`).join("");

    if (params.get("search")) searchEl.value = params.get("search");
    if (params.get("category")) catEl.value = params.get("category");

    async function fetchAndRender() {
      const qs = new URLSearchParams();
      if (searchEl.value.trim()) qs.set("search", searchEl.value.trim());
      if (catEl.value) qs.set("category", catEl.value);
      if (brandEl.value) qs.set("brand", brandEl.value);
      if (availEl.value) qs.set("availability", availEl.value);
      if (minEl.value !== "") qs.set("min_price", minEl.value);
      if (maxEl.value !== "") qs.set("max_price", maxEl.value);
      if (sortEl.value) qs.set("sort", sortEl.value);

      const data = await apiJson(`/api/products?${qs.toString()}`);
      if (brandEl.options.length <= 1 && data.brands) {
        brandEl.innerHTML =
          `<option value="">All Brands</option>` +
          data.brands.map((b) => `<option value="${esc(b)}">${esc(b)}</option>`).join("");
      }
      document.getElementById("shopResultCount").textContent = `Showing ${data.total} product${data.total === 1 ? "" : "s"}`;
      const grid = document.getElementById("shopProductsGrid");
      grid.innerHTML = data.items.length
        ? data.items.map((p) => window.KB.renderProductCard(p)).join("")
        : `<div class="card" style="grid-column:1/-1;text-align:center;padding:44px 20px;">
            <p style="margin:0 0 8px;font-weight:700;color:var(--forest-950);">No products available right now.</p>
            <p style="margin:0 0 16px;font-size:0.88rem;color:var(--ink-500);">Store inventory is updated directly by Kranti E Fasal Krishi Seva Kendra. Call or WhatsApp 9009397520 for current availability.</p>
            <a class="btn btn-whatsapp btn-sm" href="${window.KB.whatsappUrl("Namaste KRANTI BEEJ, please share current product availability.")}" target="_blank" rel="noopener">💬 WhatsApp Enquiry</a>
          </div>`;
    }

    document.getElementById("applyFiltersBtn").onclick = fetchAndRender;
    document.getElementById("resetFiltersBtn").onclick = () => {
      searchEl.value = "";
      catEl.value = "";
      brandEl.value = "";
      availEl.value = "";
      minEl.value = "";
      maxEl.value = "";
      sortEl.value = "newest";
      fetchAndRender();
    };
    [catEl, brandEl, availEl, sortEl].forEach((el) => (el.onchange = fetchAndRender));
    await fetchAndRender();
  }

  /* ======================== 3. PRODUCT DETAIL ======================== */
  async function initProductDetail() {
    const root = document.getElementById("productDetailRoot");
    if (!root) return;
    const slug = root.dataset.slug;
    const hi = window.getLang() === "hi";
    try {
      const { product: p, related } = await apiJson(`/api/products/${encodeURIComponent(slug)}`);
      const name = hi ? (p.name_hi || p.name_en) : p.name_en;
      const desc = hi ? (p.description_hi || p.description_en) : p.description_en;
      document.getElementById("breadcrumbName").textContent = name;
      const waText = `Namaste KRANTI BEEJ, I want to enquire / request order for: ${p.name_en} (${p.unit || ""}).`;
      const specsRows = Object.entries(p.specifications || {})
        .map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`)
        .join("");

      root.innerHTML = `
        <div class="product-detail-grid">
          <div class="detail-image-box">
            <img src="${esc(window.KB.optImg(p.image, false))}" alt="${esc(name)}" width="600" height="600" fetchpriority="high" decoding="async" />
          </div>
          <div>
            <div class="product-brand" style="font-size:0.86rem;">${esc(p.brand)}</div>
            <h1 style="font-family:var(--font-serif);font-size:2.3rem;margin:6px 0 8px;line-height:1.15;">${esc(name)}</h1>
            <div style="display:flex;align-items:center;gap:14px;margin-bottom:16px;">
              <div>${window.KB.formatPrice(p)}</div>
              <span class="avail-tag avail-${esc(p.availability)}">${window.KB.availLabel(p.availability)}</span>
              <span style="font-size:0.84rem;color:var(--ink-500);">${esc(p.unit)}</span>
            </div>
            <p style="color:var(--ink-700);margin-bottom:20px;">${esc(desc)}</p>

            <div style="display:flex;gap:10px;align-items:center;margin-bottom:16px;flex-wrap:wrap;">
              <label for="pdQty" style="font-weight:600;font-size:0.88rem;">Quantity:</label>
              <input id="pdQty" type="number" min="1" max="100" value="1" class="form-control" style="width:90px;" />
            </div>

            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:22px;">
              <button id="pdAddCart" class="btn btn-primary">${window.t("add_to_cart")}</button>
              <button id="pdBuyNow" class="btn btn-gold">${window.t("buy_now")}</button>
              <button id="pdWishBtn" class="btn btn-outline">♥ ${window.t("wishlist")}</button>
              <a class="btn btn-whatsapp" href="${window.KB.whatsappUrl(waText)}" target="_blank" rel="noopener">💬 ${window.t("whatsapp_enquiry")}</a>
            </div>

            <h3 style="font-family:var(--font-serif);margin-bottom:6px;">Product Specifications</h3>
            <table class="spec-table">${specsRows || "<tr><th>Store</th><td>Kranti E Fasal Krishi Seva Kendra, Rewa</td></tr>"}</table>
          </div>
        </div>
      `;

      document.getElementById("pdAddCart").onclick = () => {
        const qty = Math.max(1, parseInt(document.getElementById("pdQty").value || "1", 10));
        window.KB.addToCart(p, qty);
      };
      document.getElementById("pdBuyNow").onclick = () => {
        const qty = Math.max(1, parseInt(document.getElementById("pdQty").value || "1", 10));
        window.KB.addToCart(p, qty);
        window.location.href = "/checkout";
      };
      document.getElementById("pdWishBtn").onclick = () => window.KB.toggleWishlist(p.id);

      const relGrid = document.getElementById("relatedProductsGrid");
      if (relGrid) {
        relGrid.innerHTML = related.map((r) => window.KB.renderProductCard(r)).join("");
      }

      // Product Verified Reviews
      loadReviewsSection({
        productId: p.id,
        gridId: "productReviewsGrid",
        summaryId: "productReviewSummary",
        toggleBtnId: "toggleProdReviewBtn",
        formId: "prodReviewForm",
        ratingId: "prRating",
        titleId: "prTitle",
        commentId: "prComment",
        feedbackId: "prodReviewFeedback",
      });
    } catch (err) {
      root.innerHTML = `<div class="card notice-danger">${esc(err.message)}</div>`;
    }
  }

  /* ======================== 4. CATEGORIES PAGE ======================== */
  async function initCategories() {
    const grid = document.getElementById("categoriesFullGrid");
    if (!grid) return;
    const cats = await apiJson("/api/categories");
    grid.innerHTML = cats
      .map(
        (c) => `
        <a href="/shop?category=${encodeURIComponent(c.slug)}" class="product-card">
          <div class="product-media" style="aspect-ratio:4/3;">
            <img src="${esc(window.KB.optImg(c.image, false))}" alt="${esc(c.name_en)}" width="600" height="450" loading="lazy" decoding="async" />
          </div>
          <div class="product-body">
            <div class="product-brand">${c.product_count} item(s)</div>
            <h3 class="product-title" style="font-family:var(--font-serif);font-size:1.4rem;">${esc(c.name_en)} — ${esc(c.name_hi)}</h3>
            <p style="font-size:0.86rem;color:var(--ink-500);margin:6px 0 0;">${esc(c.description_en)}</p>
          </div>
        </a>`
      )
      .join("");
  }

  /* ======================== 5. CART PAGE ======================== */
  function initCart() {
    const root = document.getElementById("cartPageRoot");
    if (!root) return;
    const cart = window.KB.getCart();
    if (!cart.length) {
      root.innerHTML = `
        <div class="card" style="text-align:center;padding:52px;">
          <h2 style="font-family:var(--font-serif);">Your Shopping Cart is Empty</h2>
          <p style="color:var(--ink-500);">Browse our agricultural categories and add items to request an order.</p>
          <a href="/shop" class="btn btn-primary">Explore Shop</a>
        </div>`;
      return;
    }

    const subtotal = cart.reduce((s, i) => s + Number(i.price || 0) * i.quantity, 0);
    const waLines = cart.map((i) => `• ${i.name_en} x ${i.quantity}`).join("\n");
    const waMsg = `Namaste KRANTI BEEJ, I would like to request an order for:\n${waLines}\nPlease confirm availability and final price.`;

    root.innerHTML = `
      <div class="product-detail-grid grid-cart">
        <div class="card">
          ${cart
            .map(
              (item) => `
              <div style="display:flex;gap:16px;align-items:center;padding:14px 0;border-bottom:1px solid var(--border-soft);">
                <img src="${esc(window.KB.optImg(item.image, true))}" alt="${esc(item.name_en)}" width="74" height="74" loading="lazy" decoding="async" style="width:74px;height:74px;object-fit:cover;border-radius:12px;" />
                <div style="flex:1;">
                  <a href="/product/${encodeURIComponent(item.slug)}" style="font-weight:700;color:var(--forest-950);">${esc(item.name_en)}</a>
                  <div style="font-size:0.82rem;color:var(--ink-500);">${esc(item.unit)}</div>
                  <div style="font-weight:700;color:var(--forest-900);margin-top:4px;">${item.price > 0 ? `₹${item.price}` : "Price on Enquiry"}</div>
                </div>
                <div style="display:flex;align-items:center;gap:6px;">
                  <button class="btn btn-outline btn-sm" data-cart-dec="${esc(item.id)}">−</button>
                  <strong style="min-width:24px;text-align:center;">${item.quantity}</strong>
                  <button class="btn btn-outline btn-sm" data-cart-inc="${esc(item.id)}">+</button>
                </div>
                <button class="btn btn-sm" style="color:var(--danger);" data-cart-rem="${esc(item.id)}">✕</button>
              </div>`
            )
            .join("")}
        </div>
        <aside class="card">
          <h3 style="font-family:var(--font-serif);margin-top:0;">Order Request Summary</h3>
          <div style="display:flex;justify-content:space-between;margin-bottom:10px;">
            <span>Total Items</span><strong>${cart.reduce((s, i) => s + i.quantity, 0)}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;margin-bottom:16px;font-size:1.1rem;">
            <span>Estimated Subtotal</span><strong>${subtotal > 0 ? `₹${subtotal.toLocaleString("en-IN")}` : "Confirmed by Shopkeeper"}</strong>
          </div>
          <div class="notice-box notice-warn" style="font-size:0.8rem;">
            Orders are confirmed only after Kranti E Fasal Krishi Seva Kendra reviews stock &amp; accepts your request.
          </div>
          <a href="/checkout" class="btn btn-primary btn-block" style="margin-bottom:10px;">Proceed to Checkout</a>
          <a href="${window.KB.whatsappUrl(waMsg)}" target="_blank" rel="noopener" class="btn btn-whatsapp btn-block">💬 Send Order Request on WhatsApp</a>
        </aside>
      </div>
    `;

    root.querySelectorAll("[data-cart-inc]").forEach((b) => {
      b.onclick = () => {
        const it = window.KB.getCart().find((x) => x.id === b.dataset.cartInc);
        if (it) window.KB.updateCartQty(it.id, it.quantity + 1);
        initCart();
      };
    });
    root.querySelectorAll("[data-cart-dec]").forEach((b) => {
      b.onclick = () => {
        const it = window.KB.getCart().find((x) => x.id === b.dataset.cartDec);
        if (it) window.KB.updateCartQty(it.id, it.quantity - 1);
        initCart();
      };
    });
    root.querySelectorAll("[data-cart-rem]").forEach((b) => {
      b.onclick = () => {
        window.KB.removeFromCart(b.dataset.cartRem);
        initCart();
      };
    });
  }

  /* ======================== 6. CHECKOUT PAGE ======================== */
  function initCheckout() {
    const form = document.getElementById("checkoutForm");
    const listEl = document.getElementById("checkoutItemsList");
    if (!form || !listEl) return;

    const user = window.KB.getUser();
    if (user) {
      document.getElementById("coName").value = user.name || "";
      document.getElementById("coPhone").value = user.phone || "";
      document.getElementById("coEmail").value = user.email || "";
      document.getElementById("coAddress").value = user.address || "";
    }

    const cart = window.KB.getCart();
    if (!cart.length) {
      document.getElementById("checkoutRoot").innerHTML = `
        <div class="card" style="grid-column:1/-1;text-align:center;padding:44px;">
          <h3>Your cart is empty</h3>
          <a href="/shop" class="btn btn-primary">Return to Shop</a>
        </div>`;
      return;
    }

    const subtotal = cart.reduce((s, i) => s + Number(i.price || 0) * i.quantity, 0);
    listEl.innerHTML =
      cart
        .map(
          (i) =>
            `<div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border-soft);font-size:0.88rem;">
              <span>${esc(i.name_en)} × ${i.quantity}</span>
              <strong>${i.price > 0 ? `₹${(i.price * i.quantity).toLocaleString("en-IN")}` : "Enquiry"}</strong>
            </div>`
        )
        .join("") +
      `<div style="display:flex;justify-content:space-between;padding-top:14px;font-size:1.05rem;">
        <strong>Estimated Total</strong><strong>${subtotal > 0 ? `₹${subtotal.toLocaleString("en-IN")}` : "To be confirmed"}</strong>
      </div>`;

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        customer_name: document.getElementById("coName").value.trim(),
        customer_phone: document.getElementById("coPhone").value.trim(),
        customer_email: document.getElementById("coEmail").value.trim(),
        fulfillment_type: document.getElementById("coFulfillment").value,
        delivery_address: document.getElementById("coAddress").value.trim(),
        notes: document.getElementById("coNotes").value.trim(),
        items: cart.map((i) => ({ product_id: i.id, quantity: i.quantity })),
      };
      const headers = { "Content-Type": "application/json" };
      const token = window.KB.getToken();
      if (token) headers.Authorization = `Bearer ${token}`;

      try {
        const res = await apiJson("/api/orders", { method: "POST", headers, body: JSON.stringify(payload) });
        const order = res.order;
        const waNotif = res.whatsapp_notification || {};
        window.KB.clearCart();
        const waUrl = waNotif.click_to_chat_url || window.KB.whatsappUrl(`Order Request ID: ${order.order_code}`);
        const waStatusHtml = waNotif.automated_sent
          ? `<div class="notice-box notice-info">✓ Automated WhatsApp notification was sent to the shopkeeper via WhatsApp Business API.</div>`
          : `<div class="notice-box notice-warn">Click the WhatsApp button below to send your order details directly to KRANTI BEEJ (9009397520).</div>`;

        document.getElementById("checkoutRoot").style.display = "none";
        const box = document.getElementById("checkoutSuccessBox");
        box.style.display = "block";
        box.innerHTML = `
          <div class="card" style="max-width:700px;margin:0 auto;">
            <span class="offer-badge">Order Request Received • Pending Shopkeeper Acceptance</span>
            <h2 style="font-family:var(--font-serif);margin:6px 0 10px;">Request ID: ${esc(order.order_code)}</h2>
            <p>${esc(res.notice_en)}</p>
            <p style="color:var(--ink-500);font-size:0.9rem;">${esc(res.notice_hi)}</p>
            ${waStatusHtml}
            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:20px;">
              <a href="${waUrl}" target="_blank" rel="noopener" class="btn btn-whatsapp">💬 Send Order Request on WhatsApp</a>
              <a href="/track-order?code=${encodeURIComponent(order.order_code)}" class="btn btn-primary">Track Order Status</a>
              <a href="/shop" class="btn btn-outline">Continue Browsing</a>
            </div>
          </div>`;
      } catch (err) {
        window.KB.toast(err.message);
      }
    });
  }

  /* ======================== 7. TRACK ORDER ======================== */
  function initTrackOrder() {
    const form = document.getElementById("trackOrderForm");
    if (!form) return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("code")) document.getElementById("trackOrderCode").value = params.get("code");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const code = document.getElementById("trackOrderCode").value.trim();
      const phone = document.getElementById("trackOrderPhone").value.trim();
      const out = document.getElementById("trackOrderResult");
      try {
        const o = await apiJson(`/api/orders/track?order_code=${encodeURIComponent(code)}&phone=${encodeURIComponent(phone)}`);
        const historyHtml = (o.status_history || [])
          .map(
            (h) => `
            <div style="padding:10px 14px;border-left:3px solid var(--forest-700);background:var(--bg-cream);margin-bottom:8px;border-radius:0 10px 10px 0;">
              <strong style="text-transform:uppercase;font-size:0.8rem;">${esc(h.status.replace(/_/g, " "))}</strong>
              <div style="font-size:0.88rem;">${esc(h.note)}</div>
              <div style="font-size:0.75rem;color:var(--ink-500);">${new Date(h.timestamp).toLocaleString()}</div>
            </div>`
          )
          .join("");

        const isConfirmed = ["accepted", "packed", "dispatched", "delivered"].includes(o.status);
        out.innerHTML = `
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
              <h2 style="font-family:var(--font-serif);margin:0;">Order ${esc(o.order_code)}</h2>
              <span class="offer-badge" style="text-transform:uppercase;">${esc(o.status.replace(/_/g, " "))}</span>
            </div>
            <p style="font-size:0.9rem;margin:0 0 12px;"><strong>Customer:</strong> ${esc(o.customer_name)} • <strong>Fulfillment:</strong> ${esc(o.fulfillment_type.replace(/_/g, " "))}</p>
            ${
              isConfirmed
                ? `<div style="margin-bottom:14px;">
                    <a class="btn btn-primary btn-sm" href="/api/orders/${encodeURIComponent(o.order_code)}/invoice.pdf?phone=${encodeURIComponent(phone)}" target="_blank" rel="noopener">${window.t("btn_download_invoice")}</a>
                  </div>`
                : `<div class="notice-box notice-warn" style="font-size:0.82rem;">Final PDF bill will be available once Kranti E Fasal Krishi Seva Kendra confirms this order.</div>`
            }
            <h4>Items Requested</h4>
            <ul style="font-size:0.9rem;">${o.items.map((i) => `<li>${esc(i.name_en)} × ${i.quantity}</li>`).join("")}</ul>
            <h4>Status Timeline</h4>
            ${historyHtml}
          </div>`;
      } catch (err) {
        out.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
      }
    });
  }

  /* ======================== 8. LOGIN & REGISTER ======================== */
  function initLogin() {
    const tabLogin = document.getElementById("tabLoginBtn");
    const tabReg = document.getElementById("tabRegisterBtn");
    const loginForm = document.getElementById("loginForm");
    const regForm = document.getElementById("registerForm");
    const forgotForm = document.getElementById("forgotPasswordForm");
    const openForgot = document.getElementById("openForgotLink");
    const openForgotReg = document.getElementById("openForgotLinkReg");
    const backLogin = document.getElementById("backToLoginLink");
    const fb = document.getElementById("authFeedback");
    if (!loginForm) return;

    tabLogin.onclick = () => {
      loginForm.style.display = "block";
      regForm.style.display = "none";
      if (forgotForm) forgotForm.style.display = "none";
      fb.innerHTML = "";
      tabLogin.className = "btn btn-primary btn-sm";
      tabReg.className = "btn btn-outline btn-sm";
    };
    tabReg.onclick = () => {
      loginForm.style.display = "none";
      regForm.style.display = "block";
      if (forgotForm) forgotForm.style.display = "none";
      fb.innerHTML = "";
      tabReg.className = "btn btn-primary btn-sm";
      tabLogin.className = "btn btn-outline btn-sm";
    };
    if (openForgot && forgotForm) {
      const stepEmail = document.getElementById("fpStepEmail");
      const stepOtp = document.getElementById("fpStepOtp");
      const stepPass = document.getElementById("fpStepNewPass");
      const sendBtn = document.getElementById("sendOtpBtn");
      const resendBtn = document.getElementById("resendOtpBtn");
      const verifyBtn = document.getElementById("verifyOtpBtn");
      const resetBtn = document.getElementById("resetWithOtpBtn");
      let resendTimer = null;

      function resetForgotSteps() {
        stepEmail.style.display = "block";
        stepOtp.style.display = "none";
        stepPass.style.display = "none";
        forgotForm.reset();
      }

      function startResendCooldown(sec) {
        if (resendTimer) clearInterval(resendTimer);
        let left = sec || 60;
        resendBtn.disabled = true;
        resendBtn.textContent = `Resend (${left}s)`;
        resendTimer = setInterval(() => {
          left -= 1;
          if (left <= 0) {
            clearInterval(resendTimer);
            resendBtn.disabled = false;
            resendBtn.textContent = "Resend OTP";
          } else {
            resendBtn.textContent = `Resend (${left}s)`;
          }
        }, 1000);
      }

      const showForgotForm = (ev) => {
        ev.preventDefault();
        loginForm.style.display = "none";
        regForm.style.display = "none";
        forgotForm.style.display = "block";
        resetForgotSteps();
        fb.innerHTML = "";
      };

      openForgot.onclick = showForgotForm;
      if (openForgotReg) openForgotReg.onclick = showForgotForm;

      forgotForm.querySelectorAll("[data-toggle-pass]").forEach((btn) => {
        btn.onclick = () => {
          const inp = document.getElementById(btn.dataset.togglePass);
          if (!inp) return;
          const isPass = inp.type === "password";
          inp.type = isPass ? "text" : "password";
          btn.textContent = isPass ? "Hide" : "Show";
        };
      });

      async function requestOtp() {
        const email = document.getElementById("forgotEmail").value.trim();
        if (!email) {
          fb.innerHTML = `<div class="notice-box notice-danger">Please enter your registered email. / कृपया अपना पंजीकृत ईमेल दर्ज करें।</div>`;
          return;
        }
        fb.innerHTML = "";
        sendBtn.disabled = true;
        try {
          const res = await apiJson("/api/auth/forgot-password/send-otp", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email }),
          });
          fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)}</div>`;
          stepEmail.style.display = "none";
          stepOtp.style.display = "block";
          startResendCooldown(res.cooldown_seconds || 60);
        } catch (err) {
          fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
        } finally {
          sendBtn.disabled = false;
        }
      }

      sendBtn.onclick = requestOtp;
      resendBtn.onclick = requestOtp;

      verifyBtn.onclick = async () => {
        const email = document.getElementById("forgotEmail").value.trim();
        const otp = document.getElementById("forgotOtp").value.trim();
        if (!/^\d{6}$/.test(otp)) {
          fb.innerHTML = `<div class="notice-box notice-danger">Please enter a valid 6-digit OTP. / कृपया 6 अंकों का सही ओटीपी दर्ज करें।</div>`;
          return;
        }
        fb.innerHTML = "";
        verifyBtn.disabled = true;
        try {
          const res = await apiJson("/api/auth/forgot-password/verify-otp", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, otp }),
          });
          fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)}</div>`;
          stepOtp.style.display = "none";
          stepPass.style.display = "block";
        } catch (err) {
          fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
        } finally {
          verifyBtn.disabled = false;
        }
      };

      resetBtn.onclick = async () => {
        const email = document.getElementById("forgotEmail").value.trim();
        const otp = document.getElementById("forgotOtp").value.trim();
        const np = document.getElementById("fpNewPassword").value;
        const cp = document.getElementById("fpConfirmPassword").value;
        if (np !== cp) {
          fb.innerHTML = `<div class="notice-box notice-danger">Passwords do not match. / पासवर्ड मेल नहीं खाते।</div>`;
          return;
        }
        if (np.length < 8 || !/[A-Z]/.test(np) || !/[a-z]/.test(np) || !/[0-9]/.test(np)) {
          fb.innerHTML = `<div class="notice-box notice-danger">Use min 8 chars with uppercase, lowercase &amp; number. / कम से कम 8 अक्षर (बड़ा अक्षर, छोटा अक्षर और संख्या) उपयोग करें।</div>`;
          return;
        }
        fb.innerHTML = "";
        resetBtn.disabled = true;
        try {
          const res = await apiJson("/api/auth/forgot-password/reset-with-otp", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, otp, new_password: np, confirm_password: cp }),
          });
          fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)}</div>`;
          resetForgotSteps();
          forgotForm.style.display = "none";
          loginForm.style.display = "block";
          document.getElementById("loginEmail").value = email;
        } catch (err) {
          fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
        } finally {
          resetBtn.disabled = false;
        }
      };
    }
    if (backLogin && forgotForm) {
      backLogin.onclick = (ev) => {
        ev.preventDefault();
        tabLogin.click();
      };
    }

    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      fb.innerHTML = "";
      try {
        const res = await apiJson("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: document.getElementById("loginEmail").value.trim(),
            password: document.getElementById("loginPassword").value,
          }),
        });
        window.KB.setAuth(res.access_token, res.user);
        window.location.href = "/account";
      } catch (err) {
        fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
      }
    });

    regForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      fb.innerHTML = "";
      try {
        const res = await apiJson("/api/auth/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: document.getElementById("regName").value.trim(),
            email: document.getElementById("regEmail").value.trim(),
            phone: document.getElementById("regPhone").value.trim(),
            address: document.getElementById("regAddress").value.trim(),
            password: document.getElementById("regPassword").value,
          }),
        });
        window.KB.setAuth(res.access_token, res.user);
        window.location.href = "/account";
      } catch (err) {
        fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
      }
    });
  }

  /* ======================== 9. MY ACCOUNT ======================== */
  async function initAccount() {
    const root = document.getElementById("accountPageRoot");
    if (!root) return;
    const token = window.KB.getToken();
    if (!token) {
      root.innerHTML = `
        <div class="card" style="text-align:center;padding:48px;">
          <h2 style="font-family:var(--font-serif);">Please Sign In</h2>
          <p style="color:var(--ink-500);">Sign in to manage your profile, track order requests, and view your saved wishlist.</p>
          <a href="/login" class="btn btn-primary">Login / Register</a>
        </div>`;
      return;
    }

    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [me, orders, wish] = await Promise.all([
        apiJson("/api/auth/me", { headers }),
        apiJson("/api/orders/my", { headers }),
        apiJson("/api/wishlist", { headers }),
      ]);

      root.innerHTML = `
        <div class="product-detail-grid grid-account">
          <div class="card">
            <h2 style="font-family:var(--font-serif);margin-top:0;">Farmer Profile</h2>
            <p><strong>Name:</strong> ${esc(me.name)}</p>
            <p><strong>Email:</strong> ${esc(me.email)}</p>
            <p><strong>Phone:</strong> ${esc(me.phone)}</p>
            <p><strong>Address:</strong> ${esc(me.address || "Not added yet")}</p>
            ${me.role === "admin" ? `<a href="/admin" class="btn btn-gold btn-sm" style="margin-right:8px;">Open Admin Dashboard</a>` : ""}
            <button id="logoutBtn" class="btn btn-outline btn-sm">Logout</button>
          </div>
          <div class="card">
            <h2 style="font-family:var(--font-serif);margin-top:0;">Order Request History (${orders.length})</h2>
            ${
              orders.length
                ? orders
                    .map((o) => {
                      const confirmed = ["accepted", "packed", "dispatched", "delivered"].includes(o.status);
                      return `
                  <div style="padding:12px;border:1px solid var(--border-soft);border-radius:12px;margin-bottom:10px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                      <strong>${esc(o.order_code)}</strong>
                      <span class="offer-badge" style="margin:0;text-transform:uppercase;">${esc(o.status.replace(/_/g, " "))}</span>
                    </div>
                    <div style="font-size:0.84rem;color:var(--ink-500);margin-top:4px;">${o.items.length} item(s) • ${new Date(o.created_at).toLocaleDateString()}</div>
                    ${
                      confirmed
                        ? `<div style="margin-top:10px;">
                            <button type="button" class="btn btn-outline btn-sm" data-dl-invoice="${esc(o.order_code)}">${window.t("btn_download_invoice")}</button>
                          </div>`
                        : ""
                    }
                  </div>`;
                    })
                    .join("")
                : `<p style="color:var(--ink-500);">You have not placed any order requests yet.</p>`
            }
          </div>
        </div>
        <div id="wishlist" style="margin-top:36px;">
          <h2 class="section-title" style="margin-bottom:20px;">Saved Wishlist (${wish.length})</h2>
          <div class="products-grid">${
            wish.length
              ? wish.map((p) => window.KB.renderProductCard(p)).join("")
              : `<div class="card" style="grid-column:1/-1;">No items saved in your wishlist yet.</div>`
          }</div>
        </div>
      `;

      document.getElementById("logoutBtn").onclick = () => {
        window.KB.logout();
        window.location.href = "/login";
      };

      root.querySelectorAll("[data-dl-invoice]").forEach((btn) => {
        btn.onclick = async () => {
          const code = btn.dataset.dlInvoice;
          const resp = await fetch(`/api/orders/${encodeURIComponent(code)}/invoice.pdf`, {
            headers: { Authorization: `Bearer ${token}` },
          });
          if (!resp.ok) {
            window.KB.toast("Invoice is only available for confirmed orders.");
            return;
          }
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `KRANTI-BEEJ-INV-${code}.pdf`;
          a.click();
          URL.revokeObjectURL(url);
        };
      });
    } catch {
      window.KB.logout();
      window.location.href = "/login";
    }
  }

  /* ======================== 10. AI ASSISTANT & SMART RECOMMENDER ======================== */
  function initAI() {
    // Mode Switcher Tabs
    const tabRec = document.getElementById("aiTabRecommend");
    const tabChat = document.getElementById("aiTabChat");
    const recPanel = document.getElementById("aiRecommendPanel");
    const chatPanel = document.getElementById("aiChatPanel");
    if (tabRec && tabChat && recPanel && chatPanel) {
      tabRec.onclick = () => {
        recPanel.style.display = "block";
        chatPanel.style.display = "none";
        tabRec.className = "btn btn-primary btn-sm";
        tabChat.className = "btn btn-outline btn-sm";
      };
      tabChat.onclick = () => {
        recPanel.style.display = "none";
        chatPanel.style.display = "block";
        tabChat.className = "btn btn-primary btn-sm";
        tabRec.className = "btn btn-outline btn-sm";
      };
    }

    // Smart Product Recommendation Engine UI
    const recForm = document.getElementById("aiRecommendForm");
    const recGrid = document.getElementById("recResultsGrid");
    const recSum = document.getElementById("recSummaryBox");
    const cmpBar = document.getElementById("compareBar");
    const cmpHost = document.getElementById("compareTableHost");
    const cmpCount = document.getElementById("compareCountLabel");
    let lastRecs = [];
    let compareIds = [];

    function renderComparison() {
      if (!cmpBar || !cmpHost) return;
      const selected = lastRecs.filter((p) => compareIds.includes(p.id));
      if (selected.length < 2) {
        cmpBar.style.display = "none";
        return;
      }
      const hi = (document.getElementById("recLang")?.value || window.getLang()) === "hi";
      cmpBar.style.display = "block";
      cmpCount.textContent = hi
        ? `${selected.length} उत्पादों की तुलना`
        : `Side-by-Side Comparison (${selected.length} products)`;

      const cols = selected.map((p) => `<th>${esc(hi ? p.name_hi : p.name_en)}</th>`).join("");
      cmpHost.innerHTML = `
        <table class="compare-table">
          <thead><tr><th>${hi ? "विवरण" : "Attribute"}</th>${cols}</tr></thead>
          <tbody>
            <tr><th>${hi ? "ब्रांड" : "Brand"}</th>${selected.map((p) => `<td>${esc(p.brand)}</td>`).join("")}</tr>
            <tr><th>${hi ? "मूल्य" : "Price"}</th>${selected.map((p) => `<td><strong>₹${Number(p.final_price).toLocaleString("en-IN")}</strong> (${esc(p.unit)})</td>`).join("")}</tr>
            <tr><th>${hi ? "उपलब्धता" : "Stock"}</th>${selected.map((p) => `<td>${window.KB.availLabel(p.availability)} (${p.stock})</td>`).join("")}</tr>
            <tr><th>${hi ? "उपयुक्त फसलें" : "Suitable Crops"}</th>${selected.map((p) => `<td>${esc((p.suitable_crops || []).join(", ") || "—")}</td>`).join("")}</tr>
            <tr><th>${hi ? "लेबल निर्देश" : "Verified Label Note"}</th>${selected.map((p) => `<td>${esc(p.label_instructions || "Refer to official product label")}</td>`).join("")}</tr>
            <tr><th>${hi ? "सुझाव का कारण" : "Why Recommended"}</th>${selected.map((p) => `<td>${(p.why_recommended || []).map(esc).join("; ")}</td>`).join("")}</tr>
          </tbody>
        </table>`;
    }

    const clearCmp = document.getElementById("clearCompareBtn");
    if (clearCmp) {
      clearCmp.onclick = () => {
        compareIds = [];
        document.querySelectorAll("[data-compare-id]").forEach((cb) => (cb.checked = false));
        renderComparison();
      };
    }

    if (recForm && recGrid) {
      const recLangSel = document.getElementById("recLang");
      if (recLangSel) recLangSel.value = window.getLang();

      recForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const lang = document.getElementById("recLang").value;
        const crop = document.getElementById("recCrop").value;
        const location = document.getElementById("recLocation").value.trim();
        const requirement = document.getElementById("recRequirement").value;
        const crop_stage = document.getElementById("recStage").value;
        const budgetRaw = document.getElementById("recBudget").value;
        const notes = document.getElementById("recNotes").value.trim();

        recSum.innerHTML = `<p style="margin:0;">${lang === "hi" ? "उपलब्ध उत्पादों की खोज हो रही है..." : "Searching currently available KRANTI BEEJ inventory..."}</p>`;
        recGrid.innerHTML = "";
        compareIds = [];
        renderComparison();

        try {
          const data = await apiJson("/api/ai/recommend", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              language: lang,
              crop,
              location,
              requirement,
              crop_stage,
              budget_max: budgetRaw !== "" ? parseFloat(budgetRaw) : null,
              notes,
            }),
          });

          lastRecs = data.recommendations || [];
          const hi = lang === "hi";
          recSum.innerHTML = `
            <span class="offer-badge">${hi ? `${data.count} उपलब्ध उत्पाद मिले` : `${data.count} Available Product(s) Found`}</span>
            <p style="margin:8px 0 10px;color:var(--ink-900);font-weight:500;">${esc(data.summary)}</p>
            <div style="font-size:0.78rem;color:var(--earth-700);border-top:1px dashed var(--border-mid);padding-top:8px;">${esc(data.advisory)}</div>
          `;

          if (!lastRecs.length) {
            const waText = `Namaste KRANTI BEEJ, I am looking for ${requirement} for ${crop} (${crop_stage} stage) in ${location}. Please share currently available products and store pricing.`;
            recGrid.innerHTML = `
              <div class="card" style="grid-column:1/-1;text-align:center;padding:36px 20px;">
                <p style="font-weight:700;color:var(--forest-950);margin:0 0 8px;">${hi ? "वर्तमान ऑनलाइन स्टॉक में कोई मेल खाता उत्पाद उपलब्ध नहीं है।" : "No matching in-stock products found right now."}</p>
                <p style="font-size:0.88rem;color:var(--ink-500);margin:0 0 16px;">${hi ? "हम अनुपलब्ध या काल्पनिक उत्पाद नहीं दिखाते। ताज़ा स्टॉक के लिए व्हाट्सएप पर पूछें।" : "We never recommend out-of-stock or invented products. Contact our Rewa store on WhatsApp for fresh availability."}</p>
                <a class="btn btn-whatsapp btn-sm" href="${window.KB.whatsappUrl(waText)}" target="_blank" rel="noopener">💬 ${hi ? "व्हाट्सएप पर उपलब्धता पूछें" : "Check Store Availability on WhatsApp"}</a>
              </div>`;
            return;
          }

          recGrid.innerHTML = lastRecs
            .map((p) => {
              const name = hi ? p.name_hi : p.name_en;
              const desc = hi ? p.description_hi : p.description_en;
              const waMsg = `Namaste KRANTI BEEJ, I would like to order:\n• Product: ${p.name_en} (${p.unit})\n• Price: ₹${p.final_price}\n• Crop: ${crop} (${crop_stage})\n• Location: ${location}\nPlease confirm availability.`;
              const safeJson = encodeURIComponent(JSON.stringify(p));
              return `
                <article class="product-card">
                  <div class="product-media" style="aspect-ratio:4/3;">
                    <a href="/product/${encodeURIComponent(p.slug)}">
                      <img src="${esc(p.image)}" alt="${esc(name)}" loading="lazy" />
                    </a>
                    ${p.discount_percent > 0 ? `<div class="product-badges"><span class="p-badge p-badge-disc">${p.discount_percent}% OFF</span></div>` : ""}
                  </div>
                  <div class="product-body">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                      <span class="product-brand">${esc(p.brand)}</span>
                      <label style="display:inline-flex;align-items:center;gap:5px;font-size:0.78rem;font-weight:700;cursor:pointer;color:var(--forest-900);">
                        <input type="checkbox" data-compare-id="${esc(p.id)}" /> ${window.t("compare_product")}
                      </label>
                    </div>
                    <a href="/product/${encodeURIComponent(p.slug)}"><h3 class="product-title">${esc(name)}</h3></a>
                    <div class="product-unit">${esc(p.unit)} • ${hi ? "स्टॉक" : "Stock"}: ${p.stock}</div>
                    <div class="product-price-row">
                      <div>${window.KB.formatPrice(p)}</div>
                      <span class="avail-tag avail-${esc(p.availability)}">${window.KB.availLabel(p.availability)}</span>
                    </div>
                    ${desc ? `<p style="font-size:0.83rem;color:var(--ink-500);margin:0 0 8px;">${esc(desc)}</p>` : ""}
                    <div class="rec-why-box">
                      <strong>${hi ? "यह उत्पाद क्यों सुझाया गया:" : "Why Recommended:"}</strong>
                      <ul>${(p.why_recommended || []).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
                    </div>
                    ${
                      p.label_instructions
                        ? `<div style="font-size:0.78rem;color:var(--earth-700);margin-bottom:10px;"><strong>${hi ? "लेबल निर्देश:" : "Verified Label Info:"}</strong> ${esc(p.label_instructions)}</div>`
                        : ""
                    }
                    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:auto;">
                      <button type="button" class="btn btn-primary btn-sm" data-rec-buy="${safeJson}">${window.t("buy_this_product")}</button>
                      <a class="btn btn-whatsapp btn-sm" href="${window.KB.whatsappUrl(waMsg)}" target="_blank" rel="noopener">💬 ${window.t("order_on_whatsapp")}</a>
                    </div>
                  </div>
                </article>`;
            })
            .join("");

          recGrid.querySelectorAll("[data-rec-buy]").forEach((btn) => {
            btn.onclick = () => {
              const prod = JSON.parse(decodeURIComponent(btn.dataset.recBuy));
              window.KB.addToCart(prod, 1);
              window.location.href = "/checkout";
            };
          });
          recGrid.querySelectorAll("[data-compare-id]").forEach((cb) => {
            cb.onchange = () => {
              const id = cb.dataset.compareId;
              if (cb.checked) {
                if (compareIds.length >= 4) {
                  cb.checked = false;
                  window.KB.toast("You can compare up to 4 products at a time.");
                  return;
                }
                compareIds.push(id);
              } else {
                compareIds = compareIds.filter((x) => x !== id);
              }
              renderComparison();
            };
          });
        } catch (err) {
          recSum.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
        }
      });
    }

    // Farming Q&A & Crop Photo Chat
    const chatForm = document.getElementById("aiChatForm");
    const imgForm = document.getElementById("aiImageForm");
    const msgHost = document.getElementById("aiChatMessages");
    if (!chatForm || !msgHost) return;

    function appendBubble(role, text, safetyNote = "") {
      const div = document.createElement("div");
      div.className = `chat-bubble ${role}`;
      div.innerHTML = esc(text).replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
      if (safetyNote) {
        const foot = document.createElement("div");
        foot.className = "chat-safety-foot";
        foot.textContent = safetyNote;
        div.appendChild(foot);
      }
      msgHost.appendChild(div);
      msgHost.scrollTop = msgHost.scrollHeight;
    }

    const chatHistory = [];

    async function sendText(promptText) {
      appendBubble("user", promptText);
      const langSel = document.getElementById("aiLang");
      try {
        const res = await apiJson("/api/ai/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: promptText,
            language: langSel ? langSel.value : "auto",
            crop: document.getElementById("aiCrop").value.trim() || null,
            history: chatHistory.slice(-10),
          }),
        });
        if (langSel && res.detected_language && (res.detected_language === "hi" || res.detected_language === "en")) {
          langSel.value = res.detected_language;
        }
        chatHistory.push({ role: "user", content: promptText });
        chatHistory.push({ role: "assistant", content: res.reply });
        appendBubble("bot", res.reply, res.safety_notice);
      } catch (err) {
        const div = document.createElement("div");
        div.className = "notice-box notice-danger";
        div.style.margin = "4px 0";
        div.textContent = err.message || "AI service error.";
        msgHost.appendChild(div);
        msgHost.scrollTop = msgHost.scrollHeight;
      }
    }

    chatForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const inp = document.getElementById("aiChatInput");
      const val = inp.value.trim();
      if (!val) return;
      inp.value = "";
      await sendText(val);
    });

    document.querySelectorAll("[data-ai-prompt]").forEach((btn) => {
      btn.onclick = () => sendText(btn.dataset.aiPrompt);
    });

    imgForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fileInp = document.getElementById("aiImageInput");
      if (!fileInp.files.length) return;
      const note = document.getElementById("aiImageNote").value.trim() || "Uploaded crop photo for preliminary observation.";
      appendBubble("user", `[Crop Photo Uploaded] ${note}`);

      const fd = new FormData();
      fd.append("image", fileInp.files[0]);
      fd.append("message", note);
      fd.append("language", document.getElementById("aiLang").value);
      fd.append("crop", document.getElementById("aiCrop").value.trim());

      try {
        const res = await apiJson("/api/ai/analyze-image", { method: "POST", body: fd });
        const hi = document.getElementById("aiLang").value === "hi";
        const card = document.createElement("div");
        card.className = "photo-report-card";
        const prodsHtml = (res.matched_products || []).length
          ? res.matched_products
              .map((p) => {
                const pname = hi ? p.name_hi : p.name_en;
                const safeJson = encodeURIComponent(JSON.stringify(p));
                return `
                  <div style="border:1px solid var(--border-soft);border-radius:12px;padding:12px;margin-top:10px;background:var(--bg-cream);">
                    <div style="display:flex;gap:12px;align-items:center;">
                      <img src="${esc(p.image)}" alt="${esc(pname)}" style="width:58px;height:58px;object-fit:cover;border-radius:10px;" />
                      <div>
                        <strong>${esc(pname)}</strong> (${esc(p.brand)})<br />
                        <span style="font-weight:700;color:var(--forest-900);">₹${Number(p.final_price).toLocaleString("en-IN")}</span> • ${esc(p.unit)} • ${hi ? "स्टॉक" : "Stock"}: ${p.stock}
                      </div>
                    </div>
                    <div style="font-size:0.82rem;margin-top:8px;"><strong>${hi ? "यह उत्पाद क्यों मेल खाता है:" : "Why This Product Matches:"}</strong> ${esc(p.why_matches)}</div>
                    <div style="font-size:0.8rem;margin-top:6px;color:var(--earth-700);"><strong>${hi ? "सत्यापित लेबल निर्देश:" : "Verified Label Instructions:"}</strong> ${esc(p.label_instructions)}</div>
                    <div style="font-size:0.8rem;margin-top:4px;color:var(--earth-700);"><strong>${hi ? "सुरक्षा सावधानियाँ:" : "Precautions:"}</strong> ${esc(p.safety_precautions)}</div>
                    <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
                      <button type="button" class="btn btn-primary btn-sm" data-photo-buy="${safeJson}">${window.t("buy_this_product")}</button>
                    </div>
                  </div>`;
              })
              .join("")
          : `<div class="notice-box notice-warn" style="margin:8px 0 0;font-size:0.82rem;">${esc(res.no_product_reason)}</div>`;

        card.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <strong style="color:var(--forest-950);font-size:0.96rem;">${hi ? "फसल फ़ोटो विश्लेषण रिपोर्ट" : "Crop Photo Action Report"}</strong>
            <span class="conf-pill conf-${esc(res.confidence)}">${esc(res.confidence_label)}</span>
          </div>
          <div class="photo-report-sec">
            <strong>1. ${hi ? "संभावित समस्या:" : "What Problem May Be Affecting the Crop:"}</strong>
            <p style="margin:4px 0 0;">${esc(res.possible_problem)}</p>
          </div>
          <div class="photo-report-sec">
            <strong>2. ${hi ? "किसान को आगे क्या करना चाहिए:" : "What You Should Do Next:"}</strong>
            <ul>${(res.next_steps || []).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
          </div>
          <div class="photo-report-sec">
            <strong>3. ${hi ? "कृषि विशेषज्ञ पुष्टि:" : "Agriculture Expert Confirmation:"}</strong>
            <p style="margin:4px 0 0;">${esc(res.expert_advice)}</p>
          </div>
          <div class="photo-report-sec">
            <strong>4. ${hi ? "सत्यापित स्टोर उत्पाद मिलान:" : "Verified KRANTI BEEJ Store Product:"}</strong>
            ${prodsHtml}
          </div>
          <div class="photo-report-sec" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
            <a class="btn btn-whatsapp btn-sm" href="${res.whatsapp_url}" target="_blank" rel="noopener">💬 ${hi ? "दुकानदार से व्हाट्सएप पर पूछें (9009397520)" : "Ask Shopkeeper on WhatsApp (9009397520)"}</a>
          </div>
          <div class="chat-safety-foot">${esc(res.safety_notice)}</div>
        `;
        card.querySelectorAll("[data-photo-buy]").forEach((btn) => {
          btn.onclick = () => {
            const prod = JSON.parse(decodeURIComponent(btn.dataset.photoBuy));
            window.KB.addToCart(prod, 1);
            window.location.href = "/checkout";
          };
        });
        msgHost.appendChild(card);
        msgHost.scrollTop = msgHost.scrollHeight;
        imgForm.reset();
      } catch (err) {
        appendBubble("bot", `Image upload error: ${err.message}`);
      }
    });
  }

  /* ======================== 11. CONTACT ENQUIRY ======================== */
  function initContact() {
    const form = document.getElementById("contactEnquiryForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fb = document.getElementById("enquiryFeedback");
      try {
        const res = await apiJson("/api/enquiries", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: document.getElementById("enqName").value.trim(),
            phone: document.getElementById("enqPhone").value.trim(),
            email: document.getElementById("enqEmail").value.trim(),
            subject: document.getElementById("enqSubject").value.trim(),
            message: document.getElementById("enqMessage").value.trim(),
          }),
        });
        fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)}</div>`;
        form.reset();
      } catch (err) {
        fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
      }
    });
  }

  /* ======================== VERIFIED REVIEWS WIDGET ======================== */
  async function loadReviewsSection(cfg) {
    const grid = document.getElementById(cfg.gridId);
    const sumEl = document.getElementById(cfg.summaryId);
    const toggleBtn = document.getElementById(cfg.toggleBtnId);
    const form = document.getElementById(cfg.formId);
    if (!grid) return;

    const hi = window.getLang() === "hi";
    const qs = cfg.productId ? `?product_id=${encodeURIComponent(cfg.productId)}` : "";
    try {
      const data = await apiJson(`/api/reviews${qs}`);
      if (sumEl) {
        sumEl.textContent = data.count
          ? (hi ? `औसत रेटिंग: ${data.average_rating} / 5 (${data.count} सत्यापित समीक्षाएं)` : `Average Rating: ${data.average_rating} / 5 (${data.count} verified review${data.count === 1 ? "" : "s"})`)
          : (hi ? "अभी तक कोई सत्यापित समीक्षा प्रकाशित नहीं हुई है।" : "No verified reviews published yet.");
      }
      if (data.items.length) {
        grid.innerHTML = data.items
          .map((r) => {
            const stars = "★".repeat(r.rating) + "☆".repeat(5 - r.rating);
            return `
              <article class="testimonial-card">
                <div class="star-rating">${stars}</div>
                ${r.title ? `<h4 style="margin:6px 0 4px;color:var(--forest-950);">${esc(r.title)}</h4>` : ""}
                <p style="font-size:0.9rem;color:var(--ink-700);margin:6px 0 14px;">“${esc(r.comment)}”</p>
                <div class="testimonial-author">${esc(r.customer_name)} • ${new Date(r.created_at).toLocaleDateString()}</div>
              </article>`;
          })
          .join("");
      } else {
        grid.innerHTML = `
          <div class="card" style="grid-column:1/-1;text-align:center;padding:34px 20px;">
            <p style="margin:0 0 6px;font-weight:600;color:var(--forest-950);">${hi ? "अभी कोई समीक्षा उपलब्ध नहीं है।" : "Be the first verified customer to leave a review."}</p>
            <p style="margin:0;font-size:0.86rem;color:var(--ink-500);">${hi ? "सभी समीक्षाएं एडमिन सत्यापन के बाद प्रकाशित होती हैं।" : "All reviews are moderated by Kranti E Fasal Krishi Seva Kendra before publishing."}</p>
          </div>`;
      }
    } catch {}

    if (toggleBtn && form && !toggleBtn.dataset.bound) {
      toggleBtn.dataset.bound = "1";
      toggleBtn.onclick = () => {
        if (!window.KB.getToken()) {
          window.KB.toast(window.t("login_required_review"));
          window.location.href = "/login";
          return;
        }
        form.style.display = form.style.display === "none" ? "block" : "none";
      };
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fb = document.getElementById(cfg.feedbackId);
        try {
          const res = await apiJson("/api/reviews", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${window.KB.getToken()}`,
            },
            body: JSON.stringify({
              product_id: cfg.productId || null,
              rating: parseInt(document.getElementById(cfg.ratingId).value, 10),
              title: document.getElementById(cfg.titleId).value.trim(),
              comment: document.getElementById(cfg.commentId).value.trim(),
            }),
          });
          fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)}</div>`;
          form.reset();
        } catch (err) {
          fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
        }
      });
    }
  }

  /* ======================== RESET PASSWORD PAGE ======================== */
  function initResetPassword() {
    const form = document.getElementById("resetPasswordForm");
    const fb = document.getElementById("resetPasswordFeedback");
    if (!form || !fb) return;

    const params = new URLSearchParams(window.location.search);
    const token = (params.get("token") || "").trim();
    if (!token) {
      fb.innerHTML = `<div class="notice-box notice-danger">Missing or invalid password reset token. Please request a new reset link from the Login page.</div>`;
    }

    document.querySelectorAll("[data-toggle-pass]").forEach((btn) => {
      btn.onclick = () => {
        const inp = document.getElementById(btn.dataset.togglePass);
        if (!inp) return;
        const isPass = inp.type === "password";
        inp.type = isPass ? "text" : "password";
        btn.textContent = isPass ? "Hide" : "Show";
      };
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      fb.innerHTML = "";
      const np = document.getElementById("rpNewPassword").value;
      const cp = document.getElementById("rpConfirmPassword").value;
      if (np !== cp) {
        fb.innerHTML = `<div class="notice-box notice-danger">New password and confirm password do not match.</div>`;
        return;
      }
      if (np.length < 8 || !/[A-Z]/.test(np) || !/[a-z]/.test(np) || !/[0-9]/.test(np)) {
        fb.innerHTML = `<div class="notice-box notice-danger">Password must be at least 8 characters and include uppercase, lowercase, and a number.</div>`;
        return;
      }
      try {
        const res = await apiJson("/api/auth/reset-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token, new_password: np, confirm_password: cp }),
        });
        fb.innerHTML = `<div class="notice-box notice-info">${esc(res.message)} <a href="/login" style="font-weight:700;text-decoration:underline;">Sign In Now →</a></div>`;
        form.reset();
        form.style.display = "none";
      } catch (err) {
        fb.innerHTML = `<div class="notice-box notice-danger">${esc(err.message)}</div>`;
      }
    });
  }

  /* ======================== BOOTSTRAP ======================== */
  function bootPage() {
    const page = document.body.dataset.page;
    if (page === "home") initHome();
    else if (page === "shop") initShop();
    else if (page === "product") initProductDetail();
    else if (page === "categories") initCategories();
    else if (page === "cart") initCart();
    else if (page === "checkout") initCheckout();
    else if (page === "track") initTrackOrder();
    else if (page === "login") initLogin();
    else if (page === "reset_password") initResetPassword();
    else if (page === "account") initAccount();
    else if (page === "ai") initAI();
    else if (page === "contact") initContact();
  }

  document.addEventListener("DOMContentLoaded", bootPage);
  document.addEventListener("kb:langchange", () => {
    const page = document.body.dataset.page;
    if (page === "home" || page === "product") bootPage();
  });
})();
