/* Helper pembayaran Midtrans Snap (RF-13).
 *
 * Alur: POST /api/tickets/<id>/payment/midtrans -> server membuat transaksi
 * Snap dan mengembalikan snap_token + redirect_url -> browser membuka popup
 * Snap (snap.pay) atau halaman pembayaran langsung (redirect_url).
 * Status akhir TIDAK pernah dipercaya dari popup: setelah popup ditutup /
 * halaman finish dibuka, frontend memanggil ?sync=1 yang menanyakan status
 * langsung ke API Midtrans dari server, lalu memuat ulang halaman.
 */

import { api } from "./api.js";
import { toast } from "./ui.js";

let snapPromise = null;

function loadSnapScript(url, clientKey) {
  if (!url || !clientKey) return Promise.resolve(false);
  if (window.snap) return Promise.resolve(true);
  if (!snapPromise) {
    snapPromise = new Promise((resolve) => {
      const script = document.createElement("script");
      script.src = url;
      // snap.js wajib menerima Client Key lewat atribut data-client-key;
      // tanpa atribut ini snap.pay() menolak berjalan.
      script.setAttribute("data-client-key", clientKey);
      script.async = true;
      script.onload = () => resolve(true);
      script.onerror = () => {
        snapPromise = null;
        resolve(false);
      };
      document.head.appendChild(script);
    });
  }
  return snapPromise;
}

async function syncAndReload(ticketId, fallbackMessage) {
  try {
    const data = await api(`/api/tickets/${ticketId}/payment?sync=1`);
    if (data.ticket && data.ticket.status === "selesai") {
      toast("Pembayaran Midtrans diterima. Tiket lunas!", "success");
    } else if (data.payment && data.payment.status === "pending") {
      toast("Pembayaran masih diproses Midtrans. Status akan diperbarui otomatis.", "info");
    } else {
      toast(fallbackMessage || "Status pembayaran diperbarui.", "info");
    }
    window.location.reload();
  } catch {
    window.location.reload();
  }
}

/* Buat transaksi lalu buka popup Snap. Dipakai customer & kasir admin. */
export async function payWithMidtrans(ticketId) {
  const created = await api(`/api/tickets/${ticketId}/payment/midtrans`, { method: "POST" });
  const payment = created.payment || {};
  const config = created.midtrans || {};

  if (config.mock) {
    // Demo offline: tidak ada popup/halaman Midtrans, tawarkan simulasi lunas.
    toast("Mode simulasi Midtrans: gunakan tombol simulasi untuk melunasi.", "info");
    return { payment, mock: true };
  }

  const snapReady = await loadSnapScript(config.snap_js_url, config.client_key);
  if (snapReady && window.snap && payment.snap_token) {
    window.snap.pay(payment.snap_token, {
      onSuccess: () => syncAndReload(ticketId, "Pembayaran selesai. Menyinkronkan status…"),
      onPending: () => syncAndReload(ticketId),
      onError: () => {
        toast("Pembayaran gagal atau dibatalkan. Anda bisa mencoba lagi.", "error");
        syncAndReload(ticketId);
      },
      onClose: () => syncAndReload(ticketId),
    });
    return { payment, mock: false };
  }

  // Snap.js tidak termuat (offline/CSP): pakai halaman pembayaran langsung.
  if (payment.redirect_url) {
    window.open(payment.redirect_url, "_blank", "noopener");
    toast(
      "Halaman pembayaran Midtrans dibuka di tab baru. Setelah membayar di sana, " +
        "status di BISA diperbarui otomatis — tidak perlu membayar ulang.",
      "info",
    );
  } else {
    throw new Error("Snap token tidak tersedia dari server.");
  }
  return { payment, mock: false, redirected: true };
}

/* Batalkan transaksi pending (mis. ingin ganti bank VA) agar transaksi
 * baru dengan bank lain bisa dibuat. Nomor VA lama tidak berlaku. */
export async function cancelMidtransPayment(ticketId) {
  return api(`/api/tickets/${ticketId}/payment/midtrans/cancel`, { method: "POST" });
}

/* Mode demo (MIDTRANS_MOCK=1): tandai lunas lewat endpoint simulasi server. */
export async function mockSettleMidtrans(ticketId) {
  const data = await api(`/api/tickets/${ticketId}/payment/midtrans/mock-settle`, { method: "POST" });
  toast(data.message, "success");
  window.location.reload();
  return data;
}

/* Dipanggil halaman detail tiket saat kembali dari halaman finish Midtrans.
 * Parameter bisa berada di query string sebelum hash (format redirect Snap:
 * `/?order_id=...&status_code=200&transaction_status=settlement#/customer/tiket/16`)
 * atau di query setelah hash pada alur lama. */
export function midtransReturnParams() {
  const searchParams = new URLSearchParams(window.location.search || "");
  const hash = window.location.hash || "";
  const queryIndex = hash.indexOf("?");
  const hashParams = new URLSearchParams(
    queryIndex === -1 ? "" : hash.slice(queryIndex + 1),
  );
  const orderId =
    searchParams.get("order_id") || hashParams.get("order_id") || "";
  const transactionStatus =
    searchParams.get("transaction_status") ||
    hashParams.get("transaction_status") ||
    "";
  if (!orderId && !transactionStatus) return null;
  return { transactionStatus, orderId };
}
