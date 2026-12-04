"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, XCircle, Truck, AlertTriangle } from "lucide-react";
import SiteHeader from "@/components/SiteHeader";
import SiteFooter from "@/components/SiteFooter";
import { isCustomerLoggedIn } from "@/lib/auth-storage";

export default function OrderResultPage() {
  return (
    <Suspense fallback={null}>
      <OrderResultContent />
    </Suspense>
  );
}

function OrderResultContent() {
  const searchParams = useSearchParams();
  const payment = searchParams.get("payment"); // success | failed | invalid | not_found | cod
  const orderCode = searchParams.get("order_code");

  const content = {
    success: {
      icon: <CheckCircle2 size={48} className="text-circuit-signal" />,
      title: "Thanh toán thành công!",
      desc: "Đơn hàng của bạn đã được xác nhận và đang được chuẩn bị.",
    },
    cod: {
      icon: <Truck size={48} className="text-circuit-signal" />,
      title: "Đặt hàng thành công!",
      desc: "Đơn hàng sẽ được giao tới bạn, thanh toán khi nhận hàng (COD).",
    },
    failed: {
      icon: <XCircle size={48} className="text-red-400" />,
      title: "Thanh toán thất bại",
      desc: "Giao dịch không thành công. Bạn có thể thử lại hoặc chọn phương thức khác.",
    },
    invalid: {
      icon: <AlertTriangle size={48} className="text-red-400" />,
      title: "Không xác thực được giao dịch",
      desc: "Chữ ký từ cổng thanh toán không hợp lệ. Vui lòng liên hệ hỗ trợ nếu bạn đã bị trừ tiền.",
    },
    not_found: {
      icon: <AlertTriangle size={48} className="text-red-400" />,
      title: "Không tìm thấy đơn hàng",
      desc: "Đơn hàng tương ứng không tồn tại trong hệ thống.",
    },
  } as const;

  const info = content[(payment as keyof typeof content) || "failed"] || content.failed;

  const [orderInfo, setOrderInfo] = useState<any>(null);
  const [loggedIn, setLoggedIn] = useState(false);

  useEffect(() => {
    setLoggedIn(isCustomerLoggedIn());
    try {
      const stored = sessionStorage.getItem("lastOrderInfo");
      if (stored) setOrderInfo(JSON.parse(stored));
    } catch (e) {}
  }, []);

  return (
    
    <div className="min-h-screen flex flex-col bg-circuit-bg text-circuit-text">
      <SiteHeader />
      <main className="max-w-2xl mx-auto px-6 py-16 text-center">

      <div className="mt-10 flex flex-col items-center rounded-lg border border-circuit-line bg-circuit-panel p-10">
        {info.icon}
        <h1 className="font-display text-2xl text-circuit-text mt-4">{info.title}</h1>
        <p className="text-circuit-muted mt-2">{info.desc}</p>
        
        {orderInfo?.deliveryEstimate && (
          <div className="mt-4 inline-block px-4 py-2 bg-circuit-copper/10 border border-circuit-copper/30 rounded-full text-circuit-copperLight text-sm">
            <span className="font-semibold">Thời gian giao hàng dự kiến:</span> {orderInfo.deliveryEstimate}
          </div>
        )}

        {orderCode && (
          <p className="font-mono text-sm text-circuit-copperLight mt-4">Mã đơn hàng: {orderCode}</p>
        )}

        {orderInfo && (
          <div className="w-full mt-8 p-6 rounded-xl border border-circuit-line/60 bg-circuit-bg/30 text-left">
            <h3 className="font-mono text-xs text-circuit-copperLight uppercase tracking-widest font-semibold mb-4">Chi tiết đơn hàng</h3>
            <div className="space-y-3 border-b border-circuit-line/40 pb-4 mb-4">
              {orderInfo.items?.map((item: any, idx: number) => (
                <div key={idx} className="flex justify-between items-center text-sm">
                  <span className="text-circuit-text font-medium pr-4">
                    {item.name || item.product_name || "Sản phẩm"} <span className="text-circuit-muted font-mono ml-2">× {item.quantity}</span>
                  </span>
                </div>
              ))}
            </div>
            <div className="space-y-1.5 text-sm">
              {orderInfo.subtotal && (
                <div className="flex justify-between text-circuit-muted">
                  <span>Tạm tính:</span>
                  <span className="font-mono">{(orderInfo.subtotal).toLocaleString("vi-VN")}₫</span>
                </div>
              )}
              <div className="flex justify-between text-circuit-muted">
                <span>Phí vận chuyển:</span>
                <span className="font-mono">{(orderInfo.shippingFee && orderInfo.shippingFee > 0) ? `${(orderInfo.shippingFee).toLocaleString("vi-VN")}₫` : "0₫ (Miễn phí)"}</span>
              </div>
              <div className="flex justify-between text-circuit-muted">
                <span>Thuế VAT (10% - đã bao gồm):</span>
                <span className="font-mono">{(Math.round((orderInfo.total || 0) * 0.1 / 1.1)).toLocaleString("vi-VN")}₫</span>
              </div>
              {orderInfo.insurance > 0 && (
                <div className="flex justify-between text-circuit-muted">
                  <span>Bảo hiểm điện tử (3%):</span>
                  <span className="font-mono">{(orderInfo.insurance).toLocaleString("vi-VN")}₫</span>
                </div>
              )}
              {orderInfo.autoDiscount > 0 && (
                <div className="flex justify-between text-circuit-signal">
                  <span>Giảm giá tự động:</span>
                  <span className="font-mono">-{(orderInfo.autoDiscount).toLocaleString("vi-VN")}₫</span>
                </div>
              )}
              {orderInfo.discount > 0 && (
                <div className="flex justify-between text-circuit-signal">
                  <span>Khuyến mãi:</span>
                  <span className="font-mono">-{(orderInfo.discount).toLocaleString("vi-VN")}₫</span>
                </div>
              )}
              <div className="flex justify-between font-display text-lg pt-2 border-t border-circuit-line/60">
                <span>Tổng tiền:</span>
                <span className="font-mono text-circuit-signal">{(orderInfo.total).toLocaleString("vi-VN")}₫</span>
              </div>
            </div>
            
            {orderInfo.paymentMethod === "installment" && orderInfo.installment && (
              <div className="mt-4 pt-4 border-t border-circuit-line/40 space-y-2 text-sm">
                <h4 className="font-mono text-xs text-circuit-copperLight uppercase tracking-widest font-semibold mb-3">Thông tin trả góp</h4>
                <div className="flex justify-between text-circuit-muted">
                  <span>Hình thức:</span>
                  <span className="font-medium text-circuit-text">
                    {orderInfo.installment.type === "credit_card" ? "Thẻ tín dụng" : "Công ty tài chính"}
                  </span>
                </div>
                {orderInfo.installment.type === "credit_card" ? (
                  <>
                    <div className="flex justify-between text-circuit-muted">
                      <span>Ngân hàng:</span>
                      <span className="font-medium text-circuit-text">{orderInfo.installment.bank}</span>
                    </div>
                    <div className="flex justify-between text-circuit-muted">
                      <span>Loại thẻ:</span>
                      <span className="font-medium text-circuit-text">{orderInfo.installment.cardType}</span>
                    </div>
                  </>
                ) : (
                  <div className="flex justify-between text-circuit-muted">
                    <span>Công ty tài chính:</span>
                    <span className="font-medium text-circuit-text">{orderInfo.installment.financeCo}</span>
                  </div>
                )}
                <div className="flex justify-between text-circuit-muted">
                  <span>Kỳ hạn:</span>
                  <span className="font-medium text-circuit-text">{orderInfo.installment.months} tháng</span>
                </div>
                <div className="flex justify-between text-circuit-muted mt-2 pt-2 border-t border-circuit-line/20">
                  <span>Số tiền trả trước:</span>
                  <span className="font-mono font-medium text-circuit-text">{(orderInfo.installment.downPaymentAmount || 0).toLocaleString("vi-VN")}₫</span>
                </div>
                <div className="flex justify-between text-circuit-muted">
                  <span>Số tiền vay:</span>
                  <span className="font-mono font-medium text-circuit-text">{(orderInfo.installment.loanAmount || 0).toLocaleString("vi-VN")}₫</span>
                </div>
                <div className="flex justify-between text-circuit-muted">
                  <span>Góp mỗi tháng:</span>
                  <span className="font-mono font-medium text-circuit-copperLight">{(orderInfo.installment.monthlyPayment || 0).toLocaleString("vi-VN")}₫</span>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="flex gap-3 mt-8">
          <Link
            href="/"
            className="rounded-md border border-circuit-line px-5 py-2.5 text-sm text-circuit-text hover:border-circuit-copper transition-colors"
          >
            Về trang chủ
          </Link>
          <Link
            href={loggedIn ? "/orders" : `/orders/lookup${orderCode ? `?order_code=${encodeURIComponent(orderCode)}` : ""}`}
            className="rounded-md bg-circuit-copper px-5 py-2.5 text-sm font-medium text-circuit-bg hover:bg-circuit-copperLight transition-colors"
          >
            {loggedIn ? "Xem đơn hàng của tôi" : "Tra cứu đơn hàng"}
          </Link>
        </div>
      </div>
    </main>
      <SiteFooter />
    </div>
  );
}
