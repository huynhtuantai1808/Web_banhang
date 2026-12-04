import { apiClient } from "../apiClient";
import { isCustomerLoggedIn } from "../auth-storage";

export interface WishlistItemOut {
  id: number;
  product_id: string;
  product_name: string;
  product_price: number;
  product_discount_price: number | null;
  product_image_url: string | null;
  added_at: string;
}

export interface WishlistCountOut {
  count: number;
}

export async function getWishlist(): Promise<WishlistItemOut[]> {
  const { data } = await apiClient.get<WishlistItemOut[]>("/wishlist");
  return data;
}

export async function getWishlistCount(): Promise<number> {
  if (!isCustomerLoggedIn()) return 0;
  try {
    const { data } = await apiClient.get<WishlistCountOut>("/wishlist/count");
    return data.count;
  } catch {
    return 0;
  }
}

export async function addToWishlist(productId: string): Promise<void> {
  await apiClient.post(`/wishlist/${productId}`, {});
}

export async function removeFromWishlist(productId: string): Promise<void> {
  await apiClient.delete(`/wishlist/${productId}`);
}
