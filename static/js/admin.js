/* KRANTI BEEJ — Complete Secure Admin Dashboard Controller */
(function () {
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const getToken = () => localStorage.getItem("kb_admin_token") || "";
  const setToken = (t) => localStorage.setItem("kb_admin_token", t);
  const clearToken = () => localStorage.removeItem("kb_admin_token");

  function notify(msg, isError = false) {
    const el = document.getElementById("adminToast");
    if (!el) return;
    el.style.color = isError ? "#b43c32" : "#216e45";
    el.textContent = msg;
    setTimeout(() => { if (el.textContent === msg) el.textContent = ""; }, 4000);
  }

  async function api(url, opts = {}) {
    const headers = { ...(opts.headers || {}), Authorization: `Bearer ${getToken()}` };
    const res = await fetch(url, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 || res.status === 403) {
      clearToken();
      showLogin();
      throw new Error(data.detail || "Admin session expired. Please login again.");
    }
    if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    return data;
  }

  function showLogin() {
    document.getElementById("adminLoginScreen").style.display = "grid";
    document.getElementById("adminShell").style.display = "none";
  }

  function showShell() {
    document.getElementById("adminLoginScreen").style.display = "none";
    document.getElementById("adminShell").style.display = "grid";
  }

  /* ---------------- TAB: OVERVIEW & SALES ---------------- */
  async function renderOverview() {
    document.getElementById("adminViewTitle").textContent = "Dashboard Overview & Sales Reports";
    const data = await api("/api/admin/overview");
    const m = data.metrics;
    document.getElementById("adminStatusMeta").textContent = `Database mode: ${data.db_mode} • Proprietor: Sachin Singh`;
    document.getElementById("adminContent").innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Total Products</div><div class="kpi-val">${m.total_products}</div><small>${m.total_categories} categories</small></div>
        <div class="kpi-card"><div class="kpi-label">Pending Order Requests</div><div class="kpi-val" style="color:#b86e14;">${m.pending_orders}</div><small>${m.total_orders} total orders</small></div>
        <div class="kpi-card"><div class="kpi-label">Accepted Sales Value</div><div class="kpi-val">₹${m.accepted_revenue.toLocaleString("en-IN")}</div><small>Delivered: ₹${m.delivered_revenue.toLocaleString("en-IN")}</small></div>
        <div class="kpi-card"><div class="kpi-label">Stock &amp; Reviews Alerts</div><div class="kpi-val" style="color:${m.low_stock_count > 0 ? "#b43c32" : "#143325"};">${m.low_stock_count}</div><small>${m.out_of_stock_count} out of stock • ${m.pending_reviews} pending reviews</small></div>
      </div>

      ${
        data.email_configured === false
          ? `<div class="alert-banner" style="background:#fbeae8;border-color:#e5b3ae;color:#84251e;">
              <strong>⚠️ Password Reset Email Service Not Configured:</strong> Set <code>SMTP_HOST</code>, <code>SMTP_PORT</code>, <code>SMTP_USERNAME</code>, and <code>SMTP_PASSWORD</code> in your server environment variables (.env / Render Environment) to enable customer password reset emails.
            </div>`
          : ""
      }

      ${
        (data.low_stock_alerts || []).length
          ? `<div class="alert-banner">
              <strong>⚠️ Automatic Low-Stock &amp; Out-of-Stock Alerts (${data.low_stock_alerts.length})</strong>
              <div class="table-wrap" style="margin-top:10px;">
                <table class="table">
                  <thead><tr><th>Product</th><th>Brand</th><th>Current Stock</th><th>Min Stock</th><th>Alert</th></tr></thead>
                  <tbody>
                    ${data.low_stock_alerts
                      .map(
                        (a) => `<tr>
                          <td><strong>${esc(a.name_en)}</strong></td>
                          <td>${esc(a.brand)}</td>
                          <td><strong>${a.stock}</strong></td>
                          <td>${a.min_stock_level}</td>
                          <td><span class="status-pill ${a.alert_type === "out_of_stock" ? "badge-oos" : "badge-low"}">${a.alert_type === "out_of_stock" ? "OUT OF STOCK" : "LOW STOCK"}</span></td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>
            </div>`
          : ""
      }

      <div class="panel">
        <h3 style="margin-top:0;">Recent Incoming Order Requests</h3>
        ${
          data.recent_orders.length
            ? `<table class="table">
                <thead><tr><th>Order ID</th><th>Customer</th><th>Phone</th><th>Items</th><th>Status</th><th>Date</th></tr></thead>
                <tbody>
                  ${data.recent_orders
                    .map(
                      (o) => `<tr>
                        <td><strong>${esc(o.order_code)}</strong></td>
                        <td>${esc(o.customer_name)}</td>
                        <td>${esc(o.customer_phone)}</td>
                        <td>${o.items.length}</td>
                        <td><span class="status-pill">${esc(o.status.replace(/_/g, " "))}</span></td>
                        <td>${new Date(o.created_at).toLocaleString()}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>`
            : `<p style="color:#5f6c64;">No orders received yet.</p>`
        }
      </div>
    `;
  }

  /* ---------------- TAB: PRODUCTS CRUD, SEARCH/FILTER & QUICK STOCK ---------------- */
  let prodFilters = { search: "", category: "", product_type: "", active_status: "", stock_status: "" };

  async function renderProducts(editing = null) {
    document.getElementById("adminViewTitle").textContent = "Product Management System";
    const qs = new URLSearchParams();
    Object.entries(prodFilters).forEach(([k, v]) => { if (v) qs.set(k, v); });
    const [products, categories] = await Promise.all([
      api(`/api/admin/products?${qs.toString()}`),
      api("/api/admin/categories"),
    ]);

    const lowCount = products.filter((x) => x.stock_alert === "low_stock").length;
    const oosCount = products.filter((x) => x.stock_alert === "out_of_stock").length;

    const p = editing || {
      name_en: "", name_hi: "", category_slug: categories[0]?.slug || "seeds",
      product_type: "Seed", brand: "", price: 0, discount_price: "", unit: "1 Pack",
      stock: 10, min_stock_level: 5, availability: "in_stock", image: "/static/images/cat-seeds.jpg",
      description_en: "", description_hi: "", suitable_crops: [], crop_stages: [],
      approved_label_problems: [], label_instructions: "", safety_precautions: "",
      is_active: true, is_trending: false, is_bestseller: false,
    };

    document.getElementById("adminContent").innerHTML = `
      ${
        lowCount + oosCount > 0
          ? `<div class="alert-banner">
              <strong>⚠️ Stock Warning:</strong> ${oosCount} Out-of-Stock &amp; ${lowCount} Low-Stock product(s) in current list. Use the inline stock update below to restock immediately.
            </div>`
          : ""
      }

      <div class="panel">
        <h3 style="margin-top:0;">${editing ? `Edit Product: ${esc(editing.name_en)}` : "Add New Product"}</h3>
        <form id="prodForm">
          <div class="form-grid">
            <div><label>Product Name (English) *</label><input id="pNameEn" class="form-control" required value="${esc(p.name_en)}" /></div>
            <div><label>Product Name (Hindi)</label><input id="pNameHi" class="form-control" value="${esc(p.name_hi)}" /></div>
            <div><label>Brand *</label><input id="pBrand" class="form-control" required value="${esc(p.brand)}" /></div>
            <div>
              <label>Product Type *</label>
              <select id="pType" class="form-control">
                ${["Seed", "Fertilizer", "Pesticide", "Other"].map((t) => `<option value="${t}" ${t === (p.product_type || "Seed") ? "selected" : ""}>${t}</option>`).join("")}
              </select>
            </div>
            <div>
              <label>Category *</label>
              <select id="pCat" class="form-control">
                ${categories.map((c) => `<option value="${esc(c.slug)}" ${c.slug === p.category_slug ? "selected" : ""}>${esc(c.name_en)} (${esc(c.name_hi)})</option>`).join("")}
              </select>
            </div>
            <div><label>Unit / Pack Size</label><input id="pUnit" class="form-control" value="${esc(p.unit)}" placeholder="e.g., 1 kg, 500 ml, 50 kg" /></div>
            <div><label>Price (₹) *</label><input id="pPrice" class="form-control" type="number" step="0.01" min="0" required value="${p.price}" /></div>
            <div><label>Discount Price (₹, Optional — must be less than Price)</label><input id="pDiscPrice" class="form-control" type="number" step="0.01" min="0" value="${p.discount_price ?? ""}" placeholder="Leave blank if no discount" /></div>
            <div><label>Available Stock *</label><input id="pStock" class="form-control" type="number" min="0" required value="${p.stock}" /></div>
            <div><label>Min Stock Alert Level</label><input id="pMinStock" class="form-control" type="number" min="0" value="${p.min_stock_level ?? 5}" /></div>
            <div>
              <label>Availability</label>
              <select id="pAvail" class="form-control">
                ${["in_stock", "limited", "out_of_stock", "enquiry_only"].map((a) => `<option value="${a}" ${a === p.availability ? "selected" : ""}>${a}</option>`).join("")}
              </select>
            </div>
            <div>
              <label>Product Image Upload (JPG, PNG, WEBP)</label>
              <div style="display:flex;gap:10px;align-items:center;">
                <img id="pImgPreview" src="${esc(p.image)}" style="width:48px;height:48px;object-fit:cover;border-radius:8px;border:1px solid #d5cbb8;" />
                <div style="flex:1;">
                  <input id="pImg" class="form-control" value="${esc(p.image)}" />
                  <input id="pImgFile" type="file" accept="image/jpeg,image/png,image/webp" style="margin-top:4px;font-size:0.78rem;" />
                </div>
              </div>
            </div>
          </div>

          <div style="margin-top:12px;"><label>Product Description (English)</label><textarea id="pDescEn" class="form-control" rows="2">${esc(p.description_en)}</textarea></div>
          <div style="margin-top:12px;"><label>Product Description (Hindi)</label><textarea id="pDescHi" class="form-control" rows="2">${esc(p.description_hi)}</textarea></div>

          <div class="form-grid" style="margin-top:12px;">
            <div>
              <label>Suitable Crops (comma-separated, e.g., Paddy, Wheat, Vegetables)</label>
              <input id="pCrops" class="form-control" value="${esc((p.suitable_crops || []).join(", "))}" placeholder="Paddy, Wheat, Mustard" />
            </div>
            <div>
              <label>Crop Stages (comma-separated, e.g., pre_sowing, sowing, vegetative, flowering)</label>
              <input id="pStages" class="form-control" value="${esc((p.crop_stages || []).join(", "))}" placeholder="sowing, vegetative" />
            </div>
          </div>
          <div style="margin-top:12px;">
            <label>Approved Label Target Problems (comma-separated, exact manufacturer label only — used by AI Crop Doctor)</label>
            <input id="pLabelProblems" class="form-control" value="${esc((p.approved_label_problems || []).join(", "))}" placeholder="e.g., Leaf Blight, Aphids, Powdery Mildew" />
          </div>
          <div style="margin-top:12px;">
            <label>Verified Product-Label Information (exact manufacturer label instructions — never invent doses)</label>
            <textarea id="pLabelInst" class="form-control" rows="2" placeholder="Enter verified manufacturer product-label instructions only.">${esc(p.label_instructions || "")}</textarea>
          </div>
          <div style="margin-top:12px;">
            <label>Safety Precautions (Optional)</label>
            <input id="pSafety" class="form-control" value="${esc(p.safety_precautions || "")}" placeholder="e.g., Wear gloves and mask; follow Pre-Harvest Interval on label." />
          </div>

          <div style="display:flex;gap:18px;margin:14px 0;flex-wrap:wrap;font-size:0.86rem;">
            <label style="display:inline-flex;align-items:center;gap:6px;"><input id="pActive" type="checkbox" ${p.is_active !== false ? "checked" : ""} /> <strong>Active (Visible to Customers)</strong></label>
            <label style="display:inline-flex;align-items:center;gap:6px;"><input id="pTrend" type="checkbox" ${p.is_trending ? "checked" : ""} /> Trending</label>
            <label style="display:inline-flex;align-items:center;gap:6px;"><input id="pBest" type="checkbox" ${p.is_bestseller ? "checked" : ""} /> Best-Selling</label>
          </div>
          <div style="display:flex;gap:10px;">
            <button type="submit" class="btn btn-primary">${editing ? "Save Product Changes" : "Add Product"}</button>
            ${editing ? `<button type="button" id="cancelEditProd" class="btn btn-outline">Cancel</button>` : ""}
          </div>
        </form>
      </div>

      <div class="panel">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
          <h3 style="margin:0;">Store Products (${products.length})</h3>
        </div>

        <!-- Search & Filter Toolbar -->
        <div style="display:grid;grid-template-columns:1.5fr 1fr 1fr 1fr 1fr auto;gap:8px;margin-bottom:16px;">
          <input id="pfSearch" class="form-control" type="search" placeholder="Search name or brand..." value="${esc(prodFilters.search)}" />
          <select id="pfCat" class="form-control">
            <option value="">All Categories</option>
            ${categories.map((c) => `<option value="${esc(c.slug)}" ${c.slug === prodFilters.category ? "selected" : ""}>${esc(c.name_en)}</option>`).join("")}
          </select>
          <select id="pfType" class="form-control">
            <option value="">All Types</option>
            ${["Seed", "Fertilizer", "Pesticide", "Other"].map((t) => `<option value="${t}" ${t === prodFilters.product_type ? "selected" : ""}>${t}</option>`).join("")}
          </select>
          <select id="pfActive" class="form-control">
            <option value="">Active &amp; Inactive</option>
            <option value="active" ${prodFilters.active_status === "active" ? "selected" : ""}>Active Only</option>
            <option value="inactive" ${prodFilters.active_status === "inactive" ? "selected" : ""}>Inactive Only</option>
          </select>
          <select id="pfStock" class="form-control">
            <option value="">All Stock</option>
            <option value="out" ${prodFilters.stock_status === "out" ? "selected" : ""}>Out of Stock</option>
            <option value="low" ${prodFilters.stock_status === "low" ? "selected" : ""}>Low Stock</option>
            <option value="healthy" ${prodFilters.stock_status === "healthy" ? "selected" : ""}>Healthy Stock</option>
          </select>
          <button type="button" id="pfApplyBtn" class="btn btn-primary btn-sm">Filter</button>
        </div>

        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Image</th><th>Product &amp; Type</th><th>Price</th><th>Quick Stock Update</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${products
                .map(
                  (item) => `<tr>
                    <td><img src="${esc(item.image)}" style="width:44px;height:44px;object-fit:cover;border-radius:8px;" /></td>
                    <td>
                      <strong>${esc(item.name_en)}</strong><br />
                      <small>${esc(item.brand)} • ${esc(item.product_type || "Seed")} • ${esc(item.category_slug)}</small>
                    </td>
                    <td>
                      ${item.discount_price ? `<strong>₹${item.discount_price}</strong> <s style="color:#647069;font-size:0.78rem;">₹${item.price}</s>` : `<strong>₹${item.price}</strong>`}
                      <br /><small>${esc(item.unit || "")}</small>
                    </td>
                    <td>
                      <div style="display:flex;gap:6px;align-items:center;">
                        <input type="number" min="0" value="${item.stock}" id="qstk-${esc(item.id)}" class="form-control" style="width:74px;padding:5px 8px;" />
                        <button class="btn btn-outline btn-sm" data-quick-stock="${esc(item.id)}">Update</button>
                      </div>
                      ${item.stock_alert === "out_of_stock" ? `<span class="status-pill badge-oos" style="margin-top:4px;">OUT OF STOCK</span>` : ""}
                      ${item.stock_alert === "low_stock" ? `<span class="status-pill badge-low" style="margin-top:4px;">LOW STOCK (min ${item.min_stock_level ?? 5})</span>` : ""}
                    </td>
                    <td>
                      <span class="status-pill" style="${item.is_active === false ? "background:#fbeae8;color:#b43c32;" : "background:#e3f3ea;color:#1b653c;"}">
                        ${item.is_active === false ? "INACTIVE" : "ACTIVE"}
                      </span>
                    </td>
                    <td>
                      <div style="display:flex;gap:5px;flex-wrap:wrap;">
                        <button class="btn btn-gold btn-sm" data-qr-prod="${esc(item.id)}">QR Code</button>
                        <button class="btn btn-outline btn-sm" data-edit-prod="${esc(item.id)}">Edit</button>
                        <button class="btn btn-danger btn-sm" data-del-prod="${esc(item.id)}">Delete</button>
                      </div>
                    </td>
                  </tr>`
                )
                .join("") || `<tr><td colspan="6" style="text-align:center;color:#5f6c64;">No products found. Add your first product above.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    // Safe image upload with live preview
    document.getElementById("pImgFile").onchange = async (e) => {
      if (!e.target.files.length) return;
      const fd = new FormData();
      fd.append("file", e.target.files[0]);
      try {
        const up = await api("/api/admin/upload-image?folder=products", { method: "POST", body: fd });
        document.getElementById("pImg").value = up.url;
        document.getElementById("pImgPreview").src = up.url;
        notify("Image uploaded safely.");
      } catch (err) {
        notify(err.message, true);
      }
    };

    if (editing) {
      document.getElementById("cancelEditProd").onclick = () => renderProducts(null);
    }

    document.getElementById("pfApplyBtn").onclick = () => {
      prodFilters = {
        search: document.getElementById("pfSearch").value.trim(),
        category: document.getElementById("pfCat").value,
        product_type: document.getElementById("pfType").value,
        active_status: document.getElementById("pfActive").value,
        stock_status: document.getElementById("pfStock").value,
      };
      renderProducts(null);
    };

    document.getElementById("prodForm").onsubmit = async (e) => {
      e.preventDefault();
      const dPriceRaw = document.getElementById("pDiscPrice").value.trim();
      const body = {
        name_en: document.getElementById("pNameEn").value.trim(),
        name_hi: document.getElementById("pNameHi").value.trim(),
        category_slug: document.getElementById("pCat").value,
        product_type: document.getElementById("pType").value,
        brand: document.getElementById("pBrand").value.trim(),
        price: parseFloat(document.getElementById("pPrice").value || "0"),
        discount_price: dPriceRaw !== "" ? parseFloat(dPriceRaw) : null,
        unit: document.getElementById("pUnit").value.trim(),
        stock: parseInt(document.getElementById("pStock").value || "0", 10),
        min_stock_level: parseInt(document.getElementById("pMinStock").value || "5", 10),
        availability: document.getElementById("pAvail").value,
        image: document.getElementById("pImg").value.trim() || "/static/images/cat-seeds.jpg",
        description_en: document.getElementById("pDescEn").value.trim(),
        description_hi: document.getElementById("pDescHi").value.trim(),
        suitable_crops: document.getElementById("pCrops").value.split(",").map((s) => s.trim()).filter(Boolean),
        crop_stages: document.getElementById("pStages").value.split(",").map((s) => s.trim()).filter(Boolean),
        approved_label_problems: document.getElementById("pLabelProblems").value.split(",").map((s) => s.trim()).filter(Boolean),
        label_instructions: document.getElementById("pLabelInst").value.trim(),
        safety_precautions: document.getElementById("pSafety").value.trim(),
        is_active: document.getElementById("pActive").checked,
        is_demo: false,
        is_trending: document.getElementById("pTrend").checked,
        is_bestseller: document.getElementById("pBest").checked,
      };
      try {
        if (editing) {
          await api(`/api/admin/products/${editing.id}`, {
            method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
          });
          notify("Product updated.");
        } else {
          await api("/api/admin/products", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
          });
          notify("Product added to MongoDB Atlas.");
        }
        renderProducts(null);
      } catch (err) {
        notify(err.message, true);
      }
    };

    document.querySelectorAll("[data-quick-stock]").forEach((btn) => {
      btn.onclick = async () => {
        const pid = btn.dataset.quickStock;
        const val = parseInt(document.getElementById(`qstk-${pid}`).value || "0", 10);
        try {
          await api(`/api/admin/products/${pid}/stock`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ stock: val }),
          });
          notify("Stock updated.");
          renderProducts(null);
        } catch (err) {
          notify(err.message, true);
        }
      };
    });

    document.querySelectorAll("[data-qr-prod]").forEach((btn) => {
      btn.onclick = () => openProductQrModal(btn.dataset.qrProd);
    });
    document.querySelectorAll("[data-edit-prod]").forEach((btn) => {
      btn.onclick = () => renderProducts(products.find((x) => x.id === btn.dataset.editProd));
    });
    document.querySelectorAll("[data-del-prod]").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("Are you sure you want to permanently delete this product?")) return;
        await api(`/api/admin/products/${btn.dataset.delProd}`, { method: "DELETE" });
        notify("Product deleted.");
        renderProducts(null);
      };
    });
  }

  /* ---------------- PRODUCT QR CODE MODAL (PREVIEW, DOWNLOAD & PRINT) ---------------- */
  async function openProductQrModal(productId) {
    try {
      const qr = await api(`/api/admin/products/${encodeURIComponent(productId)}/qr`);
      const existing = document.getElementById("kbQrModal");
      if (existing) existing.remove();

      const backdrop = document.createElement("div");
      backdrop.id = "kbQrModal";
      backdrop.className = "qr-modal-backdrop";
      backdrop.setAttribute("role", "dialog");
      backdrop.setAttribute("aria-modal", "true");
      backdrop.setAttribute("aria-label", `QR Code for ${qr.name_en}`);
      backdrop.innerHTML = `
        <div class="qr-modal-card">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong style="color:#143325;font-size:1.05rem;">Unique Product QR Code</strong>
            <button type="button" id="closeQrModal" class="btn btn-outline btn-sm" aria-label="Close QR dialog">✕</button>
          </div>
          <div style="font-weight:700;color:#1a211d;margin-top:4px;">${esc(qr.name_en)}</div>
          <div style="font-size:0.8rem;color:#5f6c64;">${esc(qr.brand)} • ${esc(qr.unit)}</div>
          <div class="qr-svg-box" id="qrSvgHost">${qr.svg}</div>
          <div style="font-size:0.75rem;color:#5f6c64;word-break:break-all;background:#faf7f0;padding:8px 10px;border-radius:8px;margin-bottom:14px;">
            ${esc(qr.qr_url)}
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
            <button type="button" id="dlQrPngBtn" class="btn btn-primary btn-sm" style="justify-content:center;">⬇ Download PNG</button>
            <button type="button" id="dlQrSvgBtn" class="btn btn-outline btn-sm" style="justify-content:center;">⬇ Download SVG</button>
            <button type="button" id="dlQrPdfBtn" class="btn btn-gold btn-sm" style="justify-content:center;">📄 Printable PDF</button>
            <button type="button" id="printQrBtn" class="btn btn-outline btn-sm" style="justify-content:center;">🖨️ Print Label</button>
          </div>
        </div>
      `;
      document.body.appendChild(backdrop);

      const closeModal = () => {
        backdrop.remove();
        document.removeEventListener("keydown", onEsc);
      };
      const onEsc = (ev) => { if (ev.key === "Escape") closeModal(); };
      document.addEventListener("keydown", onEsc);
      document.getElementById("closeQrModal").onclick = closeModal;
      backdrop.onclick = (e) => { if (e.target === backdrop) closeModal(); };
      document.getElementById("closeQrModal").focus();

      // Download PNG (renders vector SVG to crisp 600x600 PNG)
      document.getElementById("dlQrPngBtn").onclick = () => {
        const svgBlob = new Blob([qr.svg], { type: "image/svg+xml;charset=utf-8" });
        const url = URL.createObjectURL(svgBlob);
        const img = new Image();
        img.onload = () => {
          const canvas = document.createElement("canvas");
          canvas.width = 600;
          canvas.height = 600;
          const ctx = canvas.getContext("2d");
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 0, 600, 600);
          ctx.drawImage(img, 0, 0, 600, 600);
          URL.revokeObjectURL(url);
          const a = document.createElement("a");
          a.href = canvas.toDataURL("image/png");
          a.download = `KRANTI-BEEJ-QR-${qr.slug}.png`;
          a.click();
        };
        img.src = url;
      };

      // Download SVG
      document.getElementById("dlQrSvgBtn").onclick = async () => {
        const resp = await fetch(`/api/admin/products/${encodeURIComponent(productId)}/qr.svg`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `KRANTI-BEEJ-QR-${qr.slug}.svg`;
        a.click();
        URL.revokeObjectURL(url);
      };

      // Download Printable PDF Label
      document.getElementById("dlQrPdfBtn").onclick = async () => {
        const resp = await fetch(`/api/admin/products/${encodeURIComponent(productId)}/qr.pdf`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `KRANTI-BEEJ-QR-${qr.slug}.pdf`;
        a.click();
        URL.revokeObjectURL(url);
      };

      // Direct Browser Print Label
      document.getElementById("printQrBtn").onclick = () => {
        const w = window.open("", "_blank", "width=460,height=600");
        w.document.write(`<!DOCTYPE html><html><head><title>Print QR - ${esc(qr.name_en)}</title>
          <style>body{font-family:Arial,sans-serif;text-align:center;padding:24px;color:#143325;}
          .box{border:2px solid #143325;border-radius:14px;padding:18px;max-width:320px;margin:0 auto;}
          svg{width:220px;height:220px;margin:10px auto;display:block;}
          h2{margin:0 0 2px;font-size:18px;} p{margin:4px 0;font-size:12px;color:#444;}</style></head>
          <body><div class="box"><h2>KRANTI BEEJ • क्रान्ति बीज</h2>
          <p>Kranti E Fasal Krishi Seva Kendra, Rewa</p>${qr.svg}
          <p><strong>${esc(qr.name_en)}</strong></p>
          <p>${esc(qr.brand)} • ${esc(qr.unit)}</p>
          <p>Scan to view product details &amp; order • 9009397520</p></div>
          <script>window.onload=function(){window.print();};</script></body></html>`);
        w.document.close();
      };
    } catch (err) {
      notify(err.message, true);
    }
  }

  /* ---------------- TAB: ORDERS MANAGEMENT ---------------- */
  async function renderOrders() {
    document.getElementById("adminViewTitle").textContent = "Incoming Order Requests & Status Control";
    const orders = await api("/api/admin/orders");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <table class="table">
          <thead><tr><th>Order ID</th><th>Customer</th><th>Items &amp; Address</th><th>Status</th><th>Update Status</th></tr></thead>
          <tbody>
            ${orders
              .map(
                (o) => `<tr>
                  <td><strong>${esc(o.order_code)}</strong><br /><small>${new Date(o.created_at).toLocaleDateString()}</small></td>
                  <td>${esc(o.customer_name)}<br /><small>${esc(o.customer_phone)}</small></td>
                  <td>${o.items.map((i) => `${esc(i.name_en)} × ${i.quantity}`).join("<br />")}<br /><small>${esc(o.delivery_address)}</small></td>
                  <td><span class="status-pill">${esc(o.status.replace(/_/g, " "))}</span></td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <button class="btn btn-primary btn-sm" data-ord="${esc(o.order_code)}" data-st="accepted">Accept</button>
                      <button class="btn btn-gold btn-sm" data-ord="${esc(o.order_code)}" data-st="dispatched">Dispatch</button>
                      <button class="btn btn-outline btn-sm" data-ord="${esc(o.order_code)}" data-st="delivered">Delivered</button>
                      <button class="btn btn-danger btn-sm" data-ord="${esc(o.order_code)}" data-st="rejected">Reject</button>
                      ${
                        ["accepted", "packed", "dispatched", "delivered"].includes(o.status)
                          ? `<button class="btn btn-outline btn-sm" data-adm-inv="${esc(o.order_code)}">📄 PDF Bill</button>`
                          : ""
                      }
                    </div>
                  </td>
                </tr>`
              )
              .join("") || `<tr><td colspan="5">No orders yet.</td></tr>`}
          </tbody>
        </table>
      </div>`;

    document.querySelectorAll("[data-ord]").forEach((btn) => {
      btn.onclick = async () => {
        const res = await api(`/api/admin/orders/${encodeURIComponent(btn.dataset.ord)}/status`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: btn.dataset.st }),
        });
        notify(`Order ${btn.dataset.ord} updated to ${btn.dataset.st}.`);
        if (res.whatsapp_confirmation && !res.whatsapp_confirmation.automated_sent && res.whatsapp_confirmation.click_to_chat_url) {
          if (confirm("Order confirmed! Open WhatsApp to send confirmation message to the customer?")) {
            window.open(res.whatsapp_confirmation.click_to_chat_url, "_blank", "noopener");
          }
        }
        renderOrders();
      };
    });
    document.querySelectorAll("[data-adm-inv]").forEach((btn) => {
      btn.onclick = async () => {
        const code = btn.dataset.admInv;
        const resp = await fetch(`/api/admin/orders/${encodeURIComponent(code)}/invoice.pdf`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (!resp.ok) { notify("Cannot download PDF for unconfirmed order.", true); return; }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `KRANTI-BEEJ-INV-${code}.pdf`;
        a.click();
        URL.revokeObjectURL(url);
      };
    });
  }

  /* ---------------- TAB: CATEGORIES ---------------- */
  async function renderCategories() {
    document.getElementById("adminViewTitle").textContent = "Manage Product Categories";
    const cats = await api("/api/admin/categories");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <h3 style="margin-top:0;">Add Category</h3>
        <form id="catForm" class="form-grid">
          <div><label>English Name *</label><input id="cEn" class="form-control" required /></div>
          <div><label>Hindi Name *</label><input id="cHi" class="form-control" required /></div>
          <div><label>Slug *</label><input id="cSlug" class="form-control" required placeholder="e.g., vegetable-seeds" /></div>
          <div><label>Display Order</label><input id="cOrder" class="form-control" type="number" value="${cats.length + 1}" /></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Add Category</button></div>
        </form>
      </div>
      <div class="panel">
        <table class="table">
          <thead><tr><th>Order</th><th>English</th><th>Hindi</th><th>Slug</th><th>Action</th></tr></thead>
          <tbody>
            ${cats
              .map(
                (c) => `<tr>
                  <td>${c.display_order}</td>
                  <td><strong>${esc(c.name_en)}</strong></td>
                  <td>${esc(c.name_hi)}</td>
                  <td>${esc(c.slug)}</td>
                  <td><button class="btn btn-danger btn-sm" data-del-cat="${esc(c.id)}">Delete</button></td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;

    document.getElementById("catForm").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/categories", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name_en: document.getElementById("cEn").value.trim(),
            name_hi: document.getElementById("cHi").value.trim(),
            slug: document.getElementById("cSlug").value.trim(),
            display_order: parseInt(document.getElementById("cOrder").value || "0", 10),
          }),
        });
        notify("Category created.");
        renderCategories();
      } catch (err) {
        notify(err.message, true);
      }
    };
    document.querySelectorAll("[data-del-cat]").forEach((b) => {
      b.onclick = async () => {
        if (!confirm("Delete this category?")) return;
        await api(`/api/admin/categories/${b.dataset.delCat}`, { method: "DELETE" });
        notify("Category deleted.");
        renderCategories();
      };
    });
  }

  /* ---------------- TAB: OFFERS ---------------- */
  async function renderOffers() {
    document.getElementById("adminViewTitle").textContent = "Manage Special Offers";
    const offers = await api("/api/admin/offers");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <h3 style="margin-top:0;">Create Offer</h3>
        <form id="offerForm" class="form-grid">
          <div><label>Title (English) *</label><input id="oEn" class="form-control" required /></div>
          <div><label>Title (Hindi)</label><input id="oHi" class="form-control" /></div>
          <div><label>Subtitle (English)</label><input id="oSubEn" class="form-control" /></div>
          <div><label>Badge</label><input id="oBadge" class="form-control" value="Seasonal Offer" /></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Add Offer</button></div>
        </form>
      </div>
      <div class="panel">
        <table class="table">
          <thead><tr><th>Badge</th><th>Title</th><th>Subtitle</th><th>Action</th></tr></thead>
          <tbody>
            ${offers
              .map(
                (o) => `<tr>
                  <td><span class="status-pill">${esc(o.badge)}</span></td>
                  <td><strong>${esc(o.title_en)}</strong></td>
                  <td>${esc(o.subtitle_en)}</td>
                  <td><button class="btn btn-danger btn-sm" data-del-off="${esc(o.id)}">Delete</button></td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;

    document.getElementById("offerForm").onsubmit = async (e) => {
      e.preventDefault();
      await api("/api/admin/offers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title_en: document.getElementById("oEn").value.trim(),
          title_hi: document.getElementById("oHi").value.trim(),
          subtitle_en: document.getElementById("oSubEn").value.trim(),
          badge: document.getElementById("oBadge").value.trim(),
          is_demo: false,
        }),
      });
      notify("Offer added.");
      renderOffers();
    };
    document.querySelectorAll("[data-del-off]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/admin/offers/${b.dataset.delOff}`, { method: "DELETE" });
        notify("Offer deleted.");
        renderOffers();
      };
    });
  }

  /* ---------------- TAB: BANNERS ---------------- */
  async function renderBanners() {
    document.getElementById("adminViewTitle").textContent = "Manage Website Banners";
    const banners = await api("/api/admin/banners");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <h3 style="margin-top:0;">Add / Update Homepage Banner</h3>
        <form id="bannerForm" class="form-grid">
          <div><label>Title (English) *</label><input id="bEn" class="form-control" required /></div>
          <div><label>Title (Hindi)</label><input id="bHi" class="form-control" /></div>
          <div><label>Subtitle (English)</label><input id="bSub" class="form-control" /></div>
          <div><label>Image URL</label><input id="bImg" class="form-control" value="/static/images/hero-farmer.jpg" /></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Save New Banner</button></div>
        </form>
      </div>
      <div class="panel">
        <table class="table">
          <thead><tr><th>Preview</th><th>Title</th><th>Placement</th><th>Action</th></tr></thead>
          <tbody>
            ${banners
              .map(
                (b) => `<tr>
                  <td><img src="${esc(b.image)}" style="width:72px;height:42px;object-fit:cover;border-radius:6px;" /></td>
                  <td><strong>${esc(b.title_en)}</strong><br /><small>${esc(b.subtitle_en)}</small></td>
                  <td>${esc(b.placement)}</td>
                  <td><button class="btn btn-danger btn-sm" data-del-ban="${esc(b.id)}">Delete</button></td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;

    document.getElementById("bannerForm").onsubmit = async (e) => {
      e.preventDefault();
      await api("/api/admin/banners", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title_en: document.getElementById("bEn").value.trim(),
          title_hi: document.getElementById("bHi").value.trim(),
          subtitle_en: document.getElementById("bSub").value.trim(),
          image: document.getElementById("bImg").value.trim(),
          placement: "hero",
        }),
      });
      notify("Banner saved.");
      renderBanners();
    };
    document.querySelectorAll("[data-del-ban]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/admin/banners/${b.dataset.delBan}`, { method: "DELETE" });
        notify("Banner deleted.");
        renderBanners();
      };
    });
  }

  /* ---------------- TAB: CUSTOMERS ---------------- */
  async function renderCustomers() {
    document.getElementById("adminViewTitle").textContent = "Registered Customer Accounts";
    const users = await api("/api/admin/customers");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <table class="table">
          <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Address</th><th>Joined</th></tr></thead>
          <tbody>
            ${users
              .map(
                (u) => `<tr>
                  <td><strong>${esc(u.name)}</strong></td>
                  <td>${esc(u.email)}</td>
                  <td>${esc(u.phone)}</td>
                  <td>${esc(u.address)}</td>
                  <td>${new Date(u.created_at).toLocaleDateString()}</td>
                </tr>`
              )
              .join("") || `<tr><td colspan="5">No registered customers yet.</td></tr>`}
          </tbody>
        </table>
      </div>`;
  }

  /* ---------------- TAB: ENQUIRIES ---------------- */
  async function renderEnquiries() {
    document.getElementById("adminViewTitle").textContent = "Customer Enquiries";
    const list = await api("/api/admin/enquiries");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <table class="table">
          <thead><tr><th>Customer</th><th>Subject &amp; Message</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${list
              .map(
                (e) => `<tr>
                  <td><strong>${esc(e.name)}</strong><br /><small>${esc(e.phone)}</small></td>
                  <td><strong>${esc(e.subject)}</strong><br />${esc(e.message)}</td>
                  <td><span class="status-pill">${esc(e.status)}</span></td>
                  <td>${e.status !== "resolved" ? `<button class="btn btn-primary btn-sm" data-res-enq="${esc(e.id)}">Mark Resolved</button>` : "✓ Done"}</td>
                </tr>`
              )
              .join("") || `<tr><td colspan="4">No enquiries received yet.</td></tr>`}
          </tbody>
        </table>
      </div>`;

    document.querySelectorAll("[data-res-enq]").forEach((b) => {
      b.onclick = async () => {
        await api(`/api/admin/enquiries/${b.dataset.resEnq}/resolve`, { method: "PUT" });
        notify("Enquiry marked resolved.");
        renderEnquiries();
      };
    });
  }

  /* ---------------- TAB: SHOP INFO ---------------- */
  async function renderShopInfo() {
    document.getElementById("adminViewTitle").textContent = "Manage Shop Information & Weather Location";
    const info = await fetch("/api/shop-info").then((r) => r.json());
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <form id="shopInfoForm" class="form-grid">
          <div><label>Brand Name</label><input id="sBrand" class="form-control" value="${esc(info.brand_name)}" /></div>
          <div><label>Hindi Name</label><input id="sHi" class="form-control" value="${esc(info.hindi_name)}" /></div>
          <div><label>Business Type</label><input id="sType" class="form-control" value="${esc(info.business_type)}" /></div>
          <div><label>Proprietor</label><input id="sProp" class="form-control" value="${esc(info.proprietor)}" /></div>
          <div><label>Contact Number</label><input id="sPhone" class="form-control" value="${esc(info.contact_number)}" /></div>
          <div><label>Weather Location Name</label><input id="sWLoc" class="form-control" value="${esc(info.weather_location_name)}" /></div>
          <div><label>Weather Latitude</label><input id="sWLat" class="form-control" type="number" step="0.0001" value="${info.weather_lat}" /></div>
          <div><label>Weather Longitude</label><input id="sWLon" class="form-control" type="number" step="0.0001" value="${info.weather_lon}" /></div>
          <div style="grid-column:1/-1;"><label>Address (Hindi)</label><input id="sAddrHi" class="form-control" value="${esc(info.address_hi)}" /></div>
          <div style="grid-column:1/-1;"><label>Top Announcement (English)</label><input id="sAnnEn" class="form-control" value="${esc(info.announcement_en)}" /></div>
          <div style="grid-column:1/-1;"><label>Top Announcement (Hindi)</label><input id="sAnnHi" class="form-control" value="${esc(info.announcement_hi)}" /></div>
          <div style="grid-column:1/-1;"><label>Verified Google Maps Embed URL (Optional — leave blank to use verified Rewa address)</label><input id="sMapEmbed" class="form-control" value="${esc(info.maps_embed_url || "")}" placeholder="https://www.google.com/maps/embed?..." /></div>
          <div style="grid-column:1/-1;"><label>Verified Google Maps Directions URL (Optional)</label><input id="sMapDir" class="form-control" value="${esc(info.maps_directions_url || "")}" placeholder="https://www.google.com/maps/dir/..." /></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Save Shop Information</button></div>
        </form>
      </div>`;

    document.getElementById("shopInfoForm").onsubmit = async (e) => {
      e.preventDefault();
      await api("/api/admin/shop-info", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          brand_name: document.getElementById("sBrand").value.trim(),
          hindi_name: document.getElementById("sHi").value.trim(),
          business_type: document.getElementById("sType").value.trim(),
          proprietor: document.getElementById("sProp").value.trim(),
          contact_number: document.getElementById("sPhone").value.trim(),
          weather_location_name: document.getElementById("sWLoc").value.trim(),
          weather_lat: parseFloat(document.getElementById("sWLat").value),
          weather_lon: parseFloat(document.getElementById("sWLon").value),
          address_hi: document.getElementById("sAddrHi").value.trim(),
          announcement_en: document.getElementById("sAnnEn").value.trim(),
          announcement_hi: document.getElementById("sAnnHi").value.trim(),
          maps_embed_url: document.getElementById("sMapEmbed").value.trim() || null,
          maps_directions_url: document.getElementById("sMapDir").value.trim() || null,
        }),
      });
      notify("Shop information updated live.");
    };
  }

  /* ---------------- TAB: REVIEWS MODERATION ---------------- */
  async function renderReviews() {
    document.getElementById("adminViewTitle").textContent = "Customer Reviews Moderation";
    const list = await api("/api/admin/reviews");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel table-wrap">
        <table class="table">
          <thead><tr><th>Customer</th><th>Rating</th><th>Review</th><th>Status</th><th>Moderate</th></tr></thead>
          <tbody>
            ${list
              .map(
                (r) => `<tr>
                  <td><strong>${esc(r.customer_name)}</strong><br /><small>${esc(r.customer_email || "")}</small></td>
                  <td>${"★".repeat(r.rating)} (${r.rating}/5)</td>
                  <td><strong>${esc(r.title)}</strong><br />${esc(r.comment)}</td>
                  <td><span class="status-pill">${esc(r.status)}</span></td>
                  <td>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <button class="btn btn-primary btn-sm" data-rev="${esc(r.id)}" data-rst="approved">Approve</button>
                      <button class="btn btn-outline btn-sm" data-rev="${esc(r.id)}" data-rst="hidden">Hide</button>
                      <button class="btn btn-danger btn-sm" data-rev="${esc(r.id)}" data-rst="rejected">Reject</button>
                    </div>
                  </td>
                </tr>`
              )
              .join("") || `<tr><td colspan="5">No customer reviews submitted yet.</td></tr>`}
          </tbody>
        </table>
      </div>`;

    document.querySelectorAll("[data-rev]").forEach((btn) => {
      btn.onclick = async () => {
        await api(`/api/admin/reviews/${btn.dataset.rev}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: btn.dataset.rst }),
        });
        notify(`Review marked ${btn.dataset.rst}.`);
        renderReviews();
      };
    });
  }

  /* ---------------- TAB: BACKUPS & SECURITY ---------------- */
  async function renderBackups() {
    document.getElementById("adminViewTitle").textContent = "Database Backups, Restore & Security";
    const data = await api("/api/admin/backups");
    document.getElementById("adminContent").innerHTML = `
      <div class="panel">
        <h3 style="margin-top:0;">Automated Backup Schedule &amp; Manual Snapshot</h3>
        <div style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;">
          <div>
            <label for="bkInterval">Auto-Backup Interval (Hours, 0 = disabled)</label>
            <input id="bkInterval" class="form-control" type="number" min="0" max="720" value="${data.schedule_interval_hours}" style="width:180px;" />
          </div>
          <button id="saveBkSchedBtn" class="btn btn-outline">Save Schedule</button>
          <button id="runBackupNowBtn" class="btn btn-primary">💾 Create Backup Now</button>
        </div>
      </div>

      <div class="panel table-wrap">
        <h3 style="margin-top:0;">Backup History (${data.backups.length})</h3>
        <table class="table">
          <thead><tr><th>Backup ID</th><th>Trigger</th><th>Size</th><th>Status</th><th>Date</th><th>Actions</th></tr></thead>
          <tbody>
            ${data.backups
              .map(
                (b) => `<tr>
                  <td><strong>${esc(b.backup_id)}</strong><br /><small>SHA256: ${esc((b.checksum_sha256 || "").slice(0, 14))}…</small></td>
                  <td>${esc(b.trigger)}</td>
                  <td>${(b.size_bytes / 1024).toFixed(1)} KB</td>
                  <td><span class="status-pill">${esc(b.status)}</span></td>
                  <td>${new Date(b.created_at).toLocaleString()}</td>
                  <td>
                    <button class="btn btn-outline btn-sm" data-dl-bk="${esc(b.backup_id)}">Download</button>
                    <button class="btn btn-gold btn-sm" data-rst-bk="${esc(b.backup_id)}">Restore</button>
                  </td>
                </tr>`
              )
              .join("") || `<tr><td colspan="6">No backups created yet. Click "Create Backup Now" above.</td></tr>`}
          </tbody>
        </table>
      </div>

      <div class="panel">
        <h3 style="margin-top:0;">Change Admin Password</h3>
        <form id="admChangePassForm" class="form-grid">
          <div><label>Current Password *</label><input id="cpCurr" class="form-control" type="password" required /></div>
          <div><label>New Password (min 8 chars) *</label><input id="cpNew" class="form-control" type="password" minlength="8" required /></div>
          <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Update Admin Password</button></div>
        </form>
      </div>`;

    document.getElementById("saveBkSchedBtn").onclick = async () => {
      await api("/api/admin/shop-info", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ backup_interval_hours: parseInt(document.getElementById("bkInterval").value || "24", 10) }),
      });
      notify("Backup schedule updated.");
    };
    document.getElementById("runBackupNowBtn").onclick = async () => {
      const rec = await api("/api/admin/backups", { method: "POST" });
      notify(`Backup ${rec.backup_id} completed.`);
      renderBackups();
    };
    document.querySelectorAll("[data-dl-bk]").forEach((btn) => {
      btn.onclick = async () => {
        const id = btn.dataset.dlBk;
        const resp = await fetch(`/api/admin/backups/${encodeURIComponent(id)}/download`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${id}.json`;
        a.click();
        URL.revokeObjectURL(url);
      };
    });
    document.querySelectorAll("[data-rst-bk]").forEach((btn) => {
      btn.onclick = async () => {
        const id = btn.dataset.rstBk;
        if (!confirm(`Restore database from ${id}? A pre-restore safety backup will be created automatically first.`)) return;
        await api(`/api/admin/backups/${encodeURIComponent(id)}/restore`, { method: "POST" });
        notify(`Database safely restored from ${id}.`);
        renderBackups();
      };
    });
    document.getElementById("admChangePassForm").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/auth/change-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            current_password: document.getElementById("cpCurr").value,
            new_password: document.getElementById("cpNew").value,
          }),
        });
        notify("Admin password changed successfully.");
        e.target.reset();
      } catch (err) {
        notify(err.message, true);
      }
    };
  }

  const TABS = {
    overview: renderOverview,
    products: () => renderProducts(null),
    orders: renderOrders,
    categories: renderCategories,
    offers: renderOffers,
    banners: renderBanners,
    customers: renderCustomers,
    reviews: renderReviews,
    enquiries: renderEnquiries,
    backups: renderBackups,
    shop: renderShopInfo,
  };

  function openTab(tab) {
    document.querySelectorAll(".nav-item[data-tab]").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    if (TABS[tab]) TABS[tab]().catch((e) => notify(e.message, true));
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("adminLoginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = document.getElementById("adminLoginError");
      errEl.textContent = "";
      try {
        const res = await fetch("/api/auth/admin-login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: document.getElementById("admEmail").value.trim(),
            password: document.getElementById("admPassword").value,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Login failed");
        setToken(data.access_token);
        showShell();
        openTab("overview");
      } catch (err) {
        errEl.textContent = err.message;
      }
    });

    const toggleResetBtn = document.getElementById("toggleAdminResetBtn");
    const resetForm = document.getElementById("adminResetForm");
    if (toggleResetBtn && resetForm) {
      toggleResetBtn.onclick = () => {
        resetForm.style.display = resetForm.style.display === "none" ? "block" : "none";
      };
      resetForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const errEl = document.getElementById("adminLoginError");
        errEl.textContent = "";
        try {
          const res = await fetch("/api/auth/admin-reset-password", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              email: document.getElementById("rstEmail").value.trim(),
              recovery_key: document.getElementById("rstKey").value.trim(),
              new_password: document.getElementById("rstNewPass").value,
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Reset failed");
          errEl.style.color = "#216e45";
          errEl.textContent = data.message;
          resetForm.reset();
          resetForm.style.display = "none";
        } catch (err) {
          errEl.style.color = "#b43c32";
          errEl.textContent = err.message;
        }
      });
    }

    document.querySelectorAll(".nav-item[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => openTab(btn.dataset.tab));
    });

    document.getElementById("adminLogoutBtn").addEventListener("click", () => {
      clearToken();
      showLogin();
    });

    if (getToken()) {
      showShell();
      openTab("overview");
    } else {
      showLogin();
    }
  });
})();
