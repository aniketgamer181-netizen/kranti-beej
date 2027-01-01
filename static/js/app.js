/* Global KRANTI BEEJ client store: Cart, Wishlist, Auth, Toast, WhatsApp, Product Card */
(function () {
  const WHATSAPP_NUMBER = "919009397520";

  window.KB = {
    getCart() {
      try { return JSON.parse(localStorage.getItem("kb_cart") || "[]"); }
      catch { return []; }
    },
    saveCart(items) {
      localStorage.setItem("kb_cart", JSON.stringify(items));
      this.updateBadges();
    },
    addToCart(product, qty = 1) {
      const cart = this.getCart();
      const idx = cart.findIndex((i) => i.id === product.id);
      if (idx >= 0) {
        cart[idx].quantity += qty;
      } else {
        cart.push({
          id: product.id,
          slug: product.slug,
          name_en: product.name_en,
          name_hi: product.name_hi || product.name_en,
          price: Number(product.final_price ?? product.price ?? 0),
          unit: product.unit || "",
          image: product.image || "/static/images/cat-seeds.jpg",
          quantity: qty,
        });
      }
      this.saveCart(cart);
      this.toast(window.getLang() === "hi" ? "उत्पाद कार्ट में जोड़ा गया" : "Added to cart");
    },
    updateCartQty(productId, qty) {
      let cart = this.getCart();
      if (qty <= 0) {
        cart = cart.filter((i) => i.id !== productId);
      } else {
        cart = cart.map((i) => (i.id === productId ? { ...i, quantity: qty } : i));
      }
      this.saveCart(cart);
    },
    removeFromCart(productId) {
      this.saveCart(this.getCart().filter((i) => i.id !== productId));
    },
    clearCart() {
      this.saveCart([]);
    },

    getWishlist() {
      try { return JSON.parse(localStorage.getItem("kb_wishlist") || "[]"); }
      catch { return []; }
    },
    async toggleWishlist(productId) {
      const list = this.getWishlist();
      const exists = list.includes(productId);
      const next = exists ? list.filter((id) => id !== productId) : [...list, productId];
      localStorage.setItem("kb_wishlist", JSON.stringify(next));
      this.updateBadges();
      this.toast(
        exists
          ? (window.getLang() === "hi" ? "पसंदीदा से हटाया गया" : "Removed from wishlist")
          : (window.getLang() === "hi" ? "पसंदीदा में सहेजा गया" : "Saved to wishlist")
      );
      const token = this.getToken();
      if (token) {
        try {
          await fetch(`/api/wishlist/${encodeURIComponent(productId)}`, {
            method: "POST",
            headers: { Authorization: `Bearer ${token}` },
          });
        } catch {}
      }
      return !exists;
    },

    getToken() { return localStorage.getItem("kb_token") || ""; },
    getUser() {
      try { return JSON.parse(localStorage.getItem("kb_user") || "null"); }
      catch { return null; }
    },
    setAuth(token, user) {
      localStorage.setItem("kb_token", token);
      localStorage.setItem("kb_user", JSON.stringify(user));
      this.updateBadges();
    },
    logout() {
      localStorage.removeItem("kb_token");
      localStorage.removeItem("kb_user");
      this.updateBadges();
    },

    updateBadges() {
      const cartCount = this.getCart().reduce((s, i) => s + (i.quantity || 1), 0);
      const wishCount = this.getWishlist().length;
      const cEl = document.getElementById("headerCartCount");
      const wEl = document.getElementById("headerWishCount");
      if (cEl) cEl.textContent = cartCount;
      if (wEl) wEl.textContent = wishCount;
      const accLink = document.getElementById("headerAccountLink");
      const user = this.getUser();
      if (accLink && user) {
        accLink.href = "/account";
        const lbl = accLink.querySelector(".btn-label");
        if (lbl) lbl.textContent = user.name.split(" ")[0];
      }
    },

    toast(msg) {
      const host = document.getElementById("toastContainer");
      if (!host) return;
      const div = document.createElement("div");
      div.className = "toast";
      div.textContent = msg;
      host.appendChild(div);
      setTimeout(() => div.remove(), 3000);
    },

    whatsappUrl(text) {
      return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(text)}`;
    },

    formatPrice(p) {
      const price = Number(p.final_price ?? p.price ?? 0);
      if (price <= 0) {
        return `<span class="price-main" style="font-size:0.88rem;color:var(--earth-700);">${window.t("price_on_enquiry")}</span>`;
      }
      const mrp = Number(p.price || 0);
      const disc = Number(p.discount_percent || 0);
      return `<span class="price-main">₹${price.toLocaleString("en-IN")}</span>${
        disc > 0 && mrp > price ? `<span class="price-mrp">₹${mrp.toLocaleString("en-IN")}</span>` : ""
      }`;
    },

    availLabel(avail) {
      const hi = window.getLang() === "hi";
      const map = {
        in_stock: hi ? "उपलब्ध" : "In Stock",
        limited: hi ? "सीमित स्टॉक" : "Limited",
        enquiry_only: hi ? "पूछताछ पर" : "On Enquiry",
        out_of_stock: hi ? "स्टॉक समाप्त" : "Out of Stock",
      };
      return map[avail] || map.enquiry_only;
    },

    optImg(src, thumb = false) {
      if (!src) return "/static/images/cat-seeds.webp";
      if (src.startsWith("/static/images/") && src.endsWith(".jpg")) {
        const base = src.slice(0, -4);
        if (thumb && base.includes("/cat-")) return `${base}-thumb.webp`;
        return `${base}.webp`;
      }
      return src;
    },

    renderProductCard(p) {
      const hi = window.getLang() === "hi";
      const name = hi ? (p.name_hi || p.name_en) : p.name_en;
      const wished = this.getWishlist().includes(p.id);
      const waText = `Namaste KRANTI BEEJ, I would like to enquire about: ${p.name_en} (${p.unit || ""}). Please share current availability and price.`;
      const safeJson = encodeURIComponent(JSON.stringify(p));
      const imgUrl = this.optImg(p.image, false);
      return `
        <article class="product-card">
          <div class="product-media">
            <a href="/product/${encodeURIComponent(p.slug)}">
              <img src="${imgUrl}" alt="${name}" width="600" height="600" loading="lazy" decoding="async" />
            </a>
            <div class="product-badges">
              ${p.discount_percent > 0 ? `<span class="p-badge p-badge-disc">${p.discount_percent}% OFF</span>` : ""}
            </div>
            <button class="wishlist-fab ${wished ? "active" : ""}" title="${window.t("wishlist")}" aria-label="${wished ? "Remove" : "Save"} ${name} in wishlist" aria-pressed="${wished ? "true" : "false"}" data-wish-id="${p.id}">♥</button>
          </div>
          <div class="product-body">
            <div class="product-brand">${p.brand || "KRANTI BEEJ"}</div>
            <a href="/product/${encodeURIComponent(p.slug)}"><h3 class="product-title">${name}</h3></a>
            <div class="product-unit">${p.unit || ""}</div>
            <div class="product-price-row">
              <div>${this.formatPrice(p)}</div>
              <span class="avail-tag avail-${p.availability}">${this.availLabel(p.availability)}</span>
            </div>
            <div class="product-card-actions">
              <button class="btn btn-primary btn-sm" data-add-cart="${safeJson}">${window.t("add_to_cart")}</button>
              <a class="btn btn-whatsapp btn-sm" href="${this.whatsappUrl(waText)}" target="_blank" rel="noopener" aria-label="Enquire about ${name} on WhatsApp" title="${window.t("whatsapp_enquiry")}">WA</a>
            </div>
          </div>
        </article>
      `;
    },
  };

  // Delegated click handlers for product cards
  document.addEventListener("click", async (e) => {
    const cartBtn = e.target.closest("[data-add-cart]");
    if (cartBtn) {
      const prod = JSON.parse(decodeURIComponent(cartBtn.dataset.addCart));
      window.KB.addToCart(prod, 1);
      return;
    }
    const wishBtn = e.target.closest("[data-wish-id]");
    if (wishBtn) {
      const active = await window.KB.toggleWishlist(wishBtn.dataset.wishId);
      wishBtn.classList.toggle("active", active);
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    window.applyLanguage(window.getLang(), true);
    window.KB.updateBadges();

    // Language buttons
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => window.applyLanguage(btn.dataset.lang));
    });

    // Mobile nav toggle
    const menuBtn = document.getElementById("mobileMenuBtn");
    const nav = document.getElementById("headerNav");
    if (menuBtn && nav) {
      menuBtn.addEventListener("click", () => nav.classList.toggle("open"));
    }

    // Header search submit
    const searchForm = document.getElementById("headerSearchForm");
    if (searchForm) {
      searchForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const q = (document.getElementById("headerSearchInput")?.value || "").trim();
        window.location.href = q ? `/shop?search=${encodeURIComponent(q)}` : "/shop";
      });
    }
  });
})();
