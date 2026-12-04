import uuid
import uuid as _uuid_lib
from fastapi import APIRouter, Depends, HTTPException, Request, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.db.session import get_db
from app.models.cart import Cart, CartItem
from app.models.product import Product
from app.models.order import Order, OrderItem
from app.models.promotion import Promotion
from app.models.installment import InstallmentPlan
from app.models.customer import Customer
from app.core.security import require_customer, hash_password
from app.schemas.order import OrderCreate, OrderOut, OrderItemOut, OrderCreateResponse, GuestOrderCreate
from app.services import vnpay_service
from app.services.promotion_service import validate_and_compute_discount, mark_promotion_used, PromotionError
from app.services.installment_service import create_installment_plan, CREDIT_CARD_MONTHS, FINANCE_TENURES
from app.services.discount_rule_service import compute_auto_discount

router = APIRouter(prefix="/orders", tags=["Orders (Đơn hàng)"])

VALID_GATEWAYS = ("cod", "vnpay", "credit_card", "finance", "bank_transfer")
VALID_PAYMENT_METHODS = ("full", "installment")


class _QuantityHolder:
    """Bọc số lượng cho luồng khách vãng lai — để tái dùng chung logic tính giá/chiết khấu vốn
    được viết cho (CartItem, Product) mà không cần khách vãng lai có giỏ hàng thật trong DB."""
    def __init__(self, quantity: int):
        self.quantity = quantity


import time

async def _next_order_code(db: AsyncSession) -> str:
    result = await db.execute(select(func.count()).select_from(Order))
    count = result.scalar() or 0
    # Use timestamp prefix to avoid collision
    prefix = int(time.time()) % 100000
    return f"DH{prefix:05d}{count + 1:04d}"

async def _next_customer_code(db: AsyncSession) -> str:
    result = await db.execute(select(func.count()).select_from(Customer))
    count = result.scalar() or 0
    return f"KH{count + 1:06d}"


async def _build_order_out(db: AsyncSession, order: Order) -> OrderOut:
    stmt = (
        select(OrderItem, Product.name)
        .join(Product, OrderItem.product_id == Product.id)
        .where(OrderItem.order_id == order.id)
    )
    result = await db.execute(stmt)
    items = [
        OrderItemOut(
            id=item.id,
            product_id=item.product_id,
            product_name=name,
            unit_price=float(item.unit_price),
            quantity=item.quantity,
            device_code=item.device_code,
        )
        for item, name in result.all()
    ]

    promotion_code = None
    if order.promotion_id:
        promo = await db.get(Promotion, order.promotion_id)
        promotion_code = promo.code if promo else None

    installment_result = await db.execute(
        select(InstallmentPlan.id).where(InstallmentPlan.order_id == order.id)
    )
    has_installment_plan = installment_result.scalar_one_or_none() is not None

    return OrderOut(
        id=order.id,
        order_code=order.order_code,
        total_amount=float(order.total_amount),
        discount_amount=float(order.discount_amount),
        final_amount=float(order.final_amount),
        payment_method=order.payment_method,
        payment_gateway=order.payment_gateway,
        payment_status=order.payment_status,
        status=order.status,
        shipping_address=order.shipping_address,
        created_at=order.created_at,
        items=items,
        promotion_code=promotion_code,
        has_installment_plan=has_installment_plan,
    )


async def _create_order_core(
    db: AsyncSession,
    request: Request,
    cust_uid_obj: uuid.UUID,
    cart_rows: list,
    payload: OrderCreate,
) -> tuple[Order, str | None]:
    """Logic tạo đơn hàng DÙNG CHUNG cho cả khách đã đăng nhập (giỏ hàng lấy từ DB) và khách vãng
    lai (giỏ hàng lấy trực tiếp từ request, xem `create_guest_order` bên dưới) — đảm bảo 2 luồng
    tính giá/chiết khấu/trả góp giống hệt nhau, tránh lệch logic giữa 2 nơi."""
    if payload.payment_gateway not in VALID_GATEWAYS:
        raise HTTPException(status_code=400, detail=f"payment_gateway phải là một trong {VALID_GATEWAYS}")
    if payload.payment_method not in VALID_PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail=f"payment_method phải là một trong {VALID_PAYMENT_METHODS}")
    if payload.payment_method == "installment":
        inst_type = payload.installment_type or "credit_card"
        allowed = CREDIT_CARD_MONTHS if inst_type == "credit_card" else FINANCE_TENURES
        if payload.installment_months not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Kỳ hạn {payload.installment_months} tháng không hợp lệ cho loại '{inst_type}'. "
                f"Cho phép: {allowed}",
            )
    if payload.payment_gateway == "vnpay" and not vnpay_service.is_configured():
        raise HTTPException(
            status_code=400,
            detail="Cổng thanh toán VNPay chưa được cấu hình ở Backend (thiếu VNP_TMN_CODE/VNP_HASH_SECRET "
            "trong .env). Vui lòng chọn 'cod' hoặc liên hệ quản trị viên.",
        )
    if not cart_rows:
        raise HTTPException(status_code=400, detail="Giỏ hàng đang trống")

    if payload.payment_method == "installment":
        ineligible = [p.name for _, p in cart_rows if not p.is_installment_eligible]
        if ineligible:
            raise HTTPException(
                status_code=400, detail=f"Sản phẩm sau không hỗ trợ trả góp: {', '.join(ineligible)}"
            )

    total_amount = sum(
        float(product.discount_price if product.discount_price else product.price) * item.quantity
        for item, product in cart_rows
    )

    auto_discount = await compute_auto_discount(db, cart_rows)

    promo_discount = 0.0
    promotion = None
    promo_customer_row = None
    if payload.promo_code:
        try:
            promotion, promo_discount, promo_customer_row = await validate_and_compute_discount(
                db, payload.promo_code, cust_uid_obj, total_amount - auto_discount
            )
        except PromotionError as e:
            raise HTTPException(status_code=400, detail=str(e))

    discount_amount = auto_discount + promo_discount
    insurance_fee = getattr(payload, "insurance_fee", 0.0)
    shipping_fee = getattr(payload, "shipping_fee", 0.0)
    final_amount = total_amount - discount_amount + insurance_fee + shipping_fee

    is_pre_order = any(p.stock_quantity is not None and p.stock_quantity <= 0 for _, p in cart_rows)
    
    order_status = "pending"
    if is_pre_order:
        order_status = "pre_order"
    elif payload.payment_method == "installment" or payload.payment_gateway == "cod":
        order_status = "confirmed"

    order = Order(
        id=_uuid_lib.uuid4(),
        order_code=await _next_order_code(db),
        customer_id=cust_uid_obj,
        promotion_id=promotion.id if promotion else None,
        total_amount=total_amount,
        discount_amount=discount_amount,
        insurance_fee=insurance_fee,
        shipping_fee=shipping_fee,
        final_amount=final_amount,
        payment_method=payload.payment_method,
        payment_gateway=payload.payment_gateway,
        payment_status="pending",
        status=order_status,
        shipping_address=payload.shipping_address,
    )
    db.add(order)
    await db.flush()

    for item, product in cart_rows:
        db.add(
            OrderItem(
                id=_uuid_lib.uuid4(),
                order_id=order.id,
                product_id=product.id,
                unit_price=float(product.discount_price if product.discount_price else product.price),
                quantity=item.quantity,
            )
        )

    if payload.payment_method == "installment":
        inst_type = payload.installment_type or "credit_card"
        await create_installment_plan(
            db, order.id, final_amount, payload.installment_months, inst_type, payload.down_payment
        )

    if promotion:
        await mark_promotion_used(db, promotion, promo_customer_row)

    await db.commit()
    await db.refresh(order)

    payment_url = None
    if order.payment_gateway == "vnpay":
        client_ip = request.client.host if request.client else "127.0.0.1"
        payment_url = vnpay_service.build_payment_url(
            order_code=order.order_code,
            amount_vnd=final_amount,
            order_desc=f"Thanh toan don hang {order.order_code}",
            client_ip=client_ip,
        )

    return order, payment_url


@router.post("", response_model=OrderCreateResponse, status_code=201)
async def create_order(
    payload: OrderCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    customer_id: str = Depends(require_customer),
):
    """Tạo đơn hàng từ giỏ hàng hiện tại của khách ĐÃ ĐĂNG NHẬP, sau đó xoá giỏ hàng.

    - `payment_method = "full"`: trả toàn bộ ngay — chọn thêm `payment_gateway` (`cod`/`vnpay`).
    - `payment_method = "installment"`: trả góp — bắt buộc `installment_months` (3/6/9/12), toàn bộ
      sản phẩm trong giỏ phải cho phép trả góp. Trả góp luôn thanh toán kỳ đầu qua COD.
    - `promo_code`: mã khuyến mãi tuỳ chọn — được kiểm tra lại (không tin dữ liệu từ FE).
    - Khách KHÔNG muốn đăng ký tài khoản? Dùng `POST /orders/guest` thay thế (xem bên dưới).
    """
    cust_uid_obj = _uuid_lib.UUID(customer_id)

    cart_result = await db.execute(select(Cart).where(Cart.customer_id == cust_uid_obj))
    cart = cart_result.scalar_one_or_none()
    if not cart:
        raise HTTPException(status_code=400, detail="Giỏ hàng đang trống")

    items_result = await db.execute(
        select(CartItem, Product).join(Product, CartItem.product_id == Product.id).where(CartItem.cart_id == cart.id)
    )
    cart_rows = items_result.all()

    order, payment_url = await _create_order_core(db, request, cust_uid_obj, cart_rows, payload)

    # Xoá giỏ hàng sau khi đã chuyển thành đơn hàng
    for cart_item, _ in cart_rows:
        await db.delete(cart_item)
    await db.commit()

    order_out = await _build_order_out(db, order)
    return OrderCreateResponse(order=order_out, payment_url=payment_url)


@router.post("/guest", response_model=OrderCreateResponse, status_code=201)
async def create_guest_order(payload: GuestOrderCreate, request: Request, db: AsyncSession = Depends(get_db)):
    """Đặt hàng KHÔNG CẦN ĐĂNG NHẬP — khách chỉ cần điền thông tin (họ tên, SĐT,
    địa chỉ) ngay lúc đặt hàng. Hệ thống tự tạo (hoặc tái sử dụng nếu SĐT đã từng đặt hàng) một hồ
    sơ khách hàng để lưu lại thông tin đơn hàng — khách có thể tra cứu lại qua `GET /orders/lookup`."""
    if not payload.items:
        raise HTTPException(status_code=400, detail="Giỏ hàng đang trống")

    clean_phone = payload.phone.strip()
    clean_email = payload.email.strip() if payload.email and payload.email.strip() else None

    result = await db.execute(select(Customer).where(Customer.phone == clean_phone))
    customer = result.scalar_one_or_none()
    if customer:
        if clean_email and not customer.email:
            email_owner = await db.execute(
                select(Customer.id).where(Customer.email == clean_email, Customer.id != customer.id)
            )
            if not email_owner.scalar_one_or_none():
                customer.email = clean_email
    else:
        if clean_email:
            email_owner = await db.execute(select(Customer.id).where(Customer.email == clean_email))
            if email_owner.scalar_one_or_none():
                raise HTTPException(status_code=400, detail="Email đã được sử dụng với số điện thoại khác")
        customer = Customer(
            id=_uuid_lib.uuid4(),
            customer_code=await _next_customer_code(db),
            full_name=payload.full_name,
            phone=clean_phone,
            email=clean_email,
            # Khách vãng lai không đặt mật khẩu — sinh 1 mật khẩu ngẫu nhiên
            password_hash=hash_password(str(_uuid_lib.uuid4())),
            is_verified=False,
            is_active=True,
        )
        db.add(customer)
        await db.flush()

    cart_rows = []
    for item in payload.items:
        product = await db.get(Product, item.product_id)
        if not product or product.status != "active":
            raise HTTPException(status_code=400, detail=f"Sản phẩm không tồn tại hoặc đã ngừng bán")
        cart_rows.append((_QuantityHolder(item.quantity), product))

    order_payload = OrderCreate(
        shipping_address=payload.shipping_address,
        payment_gateway=payload.payment_gateway,
        payment_method=payload.payment_method,
        installment_months=payload.installment_months,
        installment_type=payload.installment_type,
        down_payment=payload.down_payment or 0.0,
        promo_code=payload.promo_code,
        insurance_fee=payload.insurance_fee,
        shipping_fee=payload.shipping_fee,
    )
    order, payment_url = await _create_order_core(db, request, customer.id, cart_rows, order_payload)

    order_out = await _build_order_out(db, order)
    return OrderCreateResponse(order=order_out, payment_url=payment_url)


@router.get("/lookup", response_model=OrderOut)
async def lookup_order(order_code: str, phone: str, db: AsyncSession = Depends(get_db)):
    """Tra cứu đơn hàng KHÔNG CẦN ĐĂNG NHẬP — dành cho khách đặt hàng vãng lai (guest checkout).
    Chỉ cần đúng CẢ mã đơn hàng VÀ số điện thoại đã dùng lúc đặt hàng mới xem được (tránh lộ thông
    tin đơn hàng của người khác chỉ bằng cách đoán mã đơn)."""
    stmt = select(Order).join(Customer, Order.customer_id == Customer.id).where(
        Order.order_code == order_code, Customer.phone == phone
    )
    result = await db.execute(stmt)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng khớp với mã đơn và số điện thoại đã nhập")
    return await _build_order_out(db, order)


@router.get("", response_model=list[OrderOut])
async def list_my_orders(
    db: AsyncSession = Depends(get_db),
    customer_id: str = Depends(require_customer),
):
    """Tra cứu danh sách đơn hàng của khách hàng đang đăng nhập."""
    result = await db.execute(
        select(Order).where(Order.customer_id == _uuid_lib.UUID(customer_id)).order_by(Order.created_at.desc())
    )
    orders = result.scalars().all()
    return [await _build_order_out(db, o) for o in orders]


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    customer_id: str = Depends(require_customer),
):
    """Tra cứu chi tiết 1 đơn hàng — chỉ chủ đơn hàng mới xem được."""
    order = await db.get(Order, order_id)
    if not order or str(order.customer_id) != customer_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    return await _build_order_out(db, order)


from pydantic import BaseModel
class SendEmailRequest(BaseModel):
    email_type: str  # "confirmation" or "invoice"
    
@router.post("/{order_id}/send-email")
async def send_order_email(
    order_id: uuid.UUID,
    payload: SendEmailRequest = Body(...),
    db: AsyncSession = Depends(get_db),
    customer_id: str = Depends(require_customer),
):
    """Gửi email xác nhận hoặc hóa đơn điện tử cho đơn hàng này."""
    from app.services.email_service import send_order_confirmation, send_electronic_invoice
    
    order = await db.get(Order, order_id)
    if not order or str(order.customer_id) != customer_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
        
    customer = await db.get(Customer, order.customer_id)
    guest_email = customer.email if customer else None

    # Fetch items and product names
    from app.models.product import Product
    from app.models.order import OrderItem
    items_result = await db.execute(
        select(OrderItem, Product.name)
        .join(Product, OrderItem.product_id == Product.id)
        .where(OrderItem.order_id == order.id)
    )
    items = [
        {"product_name": n, "quantity": i.quantity, "unit_price": float(i.unit_price), "device_code": i.device_code}
        for i, n in items_result.all()
    ]

    if payload.email_type == "confirmation":
        send_order_confirmation(order, items, user=customer, guest_email=guest_email)
    elif payload.email_type == "invoice":
        plan = None
        if order.payment_method == "installment":
            from app.models.installment import InstallmentPlan
            plan_result = await db.execute(
                select(InstallmentPlan).where(InstallmentPlan.order_id == order.id)
            )
            plan = plan_result.scalar_one_or_none()
        send_electronic_invoice(order, items, user=customer, guest_email=guest_email, plan=plan)
    else:
        raise HTTPException(status_code=400, detail="Loại email không hợp lệ (confirmation/invoice)")
        
    return {"message": "Đã gửi email thành công"}


async def notify_preorder_customers(product_id: uuid.UUID, product_name: str):
    from app.services.email_service import send_preorder_arrived_notification
    from app.models.order import OrderItem, Order
    from app.models.customer import Customer
    from app.db.session import AsyncSessionLocal
    import logging

    try:
        async with AsyncSessionLocal() as db:
            # Find all pending/pre_order orders containing this product
            stmt = (
                select(Order, Customer.email, Customer.phone)
                .join(OrderItem, Order.id == OrderItem.order_id)
                .outerjoin(Customer, Order.customer_id == Customer.id)
                .where(
                    OrderItem.product_id == product_id,
                    Order.status == "pre_order"
                )
            )
            result = await db.execute(stmt)
            orders = result.all()

        for order, email, phone in orders:
            # Change status to pending or confirmed based on payment
            if order.payment_method == "installment" or order.payment_gateway == "cod":
                order.status = "confirmed"
            else:
                order.status = "pending"
            
            if email:
                try:
                    send_preorder_arrived_notification(product_name, email, order.order_code)
                except Exception as e:
                    logging.error(f"Failed to send pre-order notification to {email}: {e}")
            
            if phone:
                print(f"[SMS DEV] Gửi tin nhắn đến {phone}: Sản phẩm {product_name} (Đơn {order.order_code}) bạn đặt trước đã có hàng và sẵn sàng giao!")
        
        if orders:
            await db.commit()
    except Exception as e:
        logging.error(f"Error in notify_preorder_customers: {e}")

