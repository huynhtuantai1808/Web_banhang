import { apiClient } from "../apiClient";

export interface OrderItemOut {
  id: string;
  product_id: string;
  product_name: string;
  unit_price: number;
  quantity: number;
  device_code?: string | null;
}

export interface OrderOut {
  id: string;
  order_code: string;
  total_amount: number;
  discount_amount: number;
  final_amount: number;
  payment_method: "full" | "installment";
  payment_gateway: "cod" | "vnpay" | "credit_card" | "finance" | "bank_transfer";
  payment_status: "pending" | "paid" | "failed";
  status: string;
  shipping_address?: string | null;
  created_at: string;
  items: OrderItemOut[];
  promotion_code?: string | null;
  has_installment_plan: boolean;
}

export interface OrderCreateResponse {
  order: OrderOut;
  payment_url?: string | null; // có giá trị nếu chọn VNPay — FE cần redirect (window.location.href) sang đây
}

export interface CreateOrderInput {
  shippingAddress: string;
  gateway?: "cod" | "vnpay" | "credit_card" | "finance" | "bank_transfer";
  paymentMethod?: "full" | "installment";
  installmentMonths?: number;
  installmentType?: "credit_card" | "finance";
  promoCode?: string;
  downPayment?: number;
  insuranceFee?: number;
  shippingFee?: number;
}

/** Tạo đơn hàng từ giỏ hàng hiện tại. */
export async function createOrder(input: CreateOrderInput): Promise<OrderCreateResponse> {
  const { data } = await apiClient.post<OrderCreateResponse>("/orders", {
    shipping_address: input.shippingAddress,
    payment_gateway: input.gateway ?? "cod",
    payment_method: input.paymentMethod ?? "full",
    installment_months: input.installmentMonths,
    installment_type: input.installmentType,
    promo_code: input.promoCode || undefined,
    down_payment: input.downPayment,
    insurance_fee: input.insuranceFee,
    shipping_fee: input.shippingFee,
  });
  return data;
}

export async function listMyOrders(): Promise<OrderOut[]> {
  const { data } = await apiClient.get<OrderOut[]>("/orders");
  return data;
}

export async function getOrder(orderId: string): Promise<OrderOut> {
  const { data } = await apiClient.get<OrderOut>(`/orders/${orderId}`);
  return data;
}

export interface GuestOrderInput {
  fullName: string;
  phone: string;
  email?: string;
  shippingAddress: string;
  gateway?: "cod" | "vnpay" | "credit_card" | "finance" | "bank_transfer";
  paymentMethod?: "full" | "installment";
  installmentMonths?: number;
  installmentType?: "credit_card" | "finance";
  downPayment?: number;
  promoCode?: string;
  insuranceFee?: number;
  shippingFee?: number;
  items: { productId: string; quantity: number }[];
}

/** Đặt hàng KHÔNG CẦN đăng ký tài khoản — khách điền thông tin ngay lúc đặt hàng. */
export async function createGuestOrder(input: GuestOrderInput): Promise<OrderCreateResponse> {
  const { data } = await apiClient.post<OrderCreateResponse>("/orders/guest", {
    full_name: input.fullName,
    phone: input.phone,
    email: input.email || undefined,
    shipping_address: input.shippingAddress,
    payment_gateway: input.gateway ?? "cod",
    payment_method: input.paymentMethod ?? "full",
    installment_months: input.installmentMonths,
    installment_type: input.installmentType,
    down_payment: input.downPayment,
    promo_code: input.promoCode || undefined,
    insurance_fee: input.insuranceFee,
    shipping_fee: input.shippingFee,
    items: input.items.map((i) => ({ product_id: i.productId, quantity: i.quantity })),
  });
  return data;
}

/** Tra cứu đơn hàng không cần đăng nhập — cần đúng mã đơn + số điện thoại đã dùng lúc đặt hàng. */
export async function lookupOrder(orderCode: string, phone: string): Promise<OrderOut> {
  const { data } = await apiClient.get<OrderOut>("/orders/lookup", { params: { order_code: orderCode, phone } });
  return data;
}

/** Yêu cầu gửi email (confirmation / invoice) cho khách hàng (Frontend) */
export async function sendOrderEmail(orderId: string, emailType: "confirmation" | "invoice"): Promise<{ message: string }> {
  const { data } = await apiClient.post<{ message: string }>(`/orders/${orderId}/send-email`, { email_type: emailType });
  return data;
}
