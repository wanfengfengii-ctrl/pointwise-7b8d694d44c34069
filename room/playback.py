from room.eligibility import require_first_play_permission
from room.receipts import PlayReceipt, find_receipt, insert_receipt, last_play_sequence
from protocol import Problem, atomic


def submit_play(db, order_id, request_id, ref):
    with atomic(db):
        receipt = find_receipt(db, order_id, request_id)
        if receipt is not None:
            if receipt.frame.ref != ref:
                raise Problem(409, 'play_request_conflict')
            return receipt
        frame = require_first_play_permission(db, order_id, ref)
        receipt = PlayReceipt(order_id, request_id, last_play_sequence(db, order_id) + 1, frame)
        insert_receipt(db, receipt)
        return receipt
