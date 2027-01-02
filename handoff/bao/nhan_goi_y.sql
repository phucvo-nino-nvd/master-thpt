-- Add the 17 links from PR 43 and the 10 replacement guest links to the existing bank.
-- Apply after deploying the corresponding bank. Existing links and progress are retained.
BEGIN IMMEDIATE;
INSERT INTO question_knowledge (question_id, knowledge_id) VALUES
    ('03104977-49c0-5cec-8337-ed6d8a15a08c', 'DIEN_TICH_GIOI_HAN_BOI_HAI_DO_THI'),
    ('202c49c0-0ca4-5e7a-a74c-960c7f788f23', 'DUONG_TIEM_CAN_NGANG'),
    ('21e4dbfe-9ee3-5689-b7eb-9e584c135334', 'PHUONG_TRINH_MAT_CAU'),
    ('2eefe1f2-e279-50be-a025-8d624f227830', 'BIEU_THUC_TOA_DO_TICH_VO_HUONG'),
    ('30ca8c7e-b383-5523-9c5a-4170a834c9de', 'DO_LECH_CHUAN_MAU_GHEP_NHOM'),
    ('38558e16-cabb-51c7-b47d-29532d08fa87', 'DIEM_CUC_TRI'),
    ('476efdee-a6d0-5565-b2d3-07727fb000b1', 'TOA_DO_VECTO_TRONG_KG'),
    ('5610ef1c-5c3b-511a-a247-99f0a06d3e6b', 'DIEM_CUC_TRI'),
    ('596294bb-4f94-51a2-8b8f-9dd87c99481d', 'XAC_SUAT_DIEU_KIEN'),
    ('615dc1ef-4863-507e-8fca-ed52db257def', 'BANG_BIEN_THIEN'),
    ('6d233635-ef9d-5322-95b9-85b88a1f836d', 'NGUYEN_HAM'),
    ('700d6665-7a32-5c42-81d1-cfb8f346b29b', 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG'),
    ('7c5cd9da-76a8-525c-a54b-dbdc5763adbd', 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG'),
    ('833d5880-6498-5c25-b8ce-c0c4dbcef0cb', 'PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT'),
    ('839efd7b-1f90-5251-a4de-a0e64f815969', 'PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT'),
    ('98664938-6f3b-5f66-b5a7-63122fc2988f', 'DAO_HAM'),
    ('a5e32df9-73a1-5b41-a29a-322130378d31', 'CONG_THUC_XAC_SUAT_TOAN_PHAN'),
    ('a8ba70a3-8109-534f-8cf0-5270bf43c28b', 'PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT'),
    ('adcd6370-cc98-5e8e-bffb-d645b2517818', 'LUY_THUA_VOI_SO_MU_THUC'),
    ('adcd6370-cc98-5e8e-bffb-d645b2517818', 'TAP_XAC_DINH'),
    ('b1381aaf-ecfe-58e7-82bf-f69fb0c1164d', 'XAC_SUAT_DIEU_KIEN'),
    ('b594b348-cc8e-5fd8-bc17-efbaa5cadff1', 'PHUONG_TRINH_THAM_SO_DUONG_THANG_FORMULA'),
    ('bf7e928d-e500-5569-8f0d-842d688efe75', 'NGUYEN_HAM'),
    ('c90148e7-7c62-5081-818d-62b319d48328', 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG'),
    ('c90148e7-7c62-5081-818d-62b319d48328', 'PHUONG_TRINH_TONG_QUAT_MAT_PHANG'),
    ('f11fdc59-1c49-57bf-ada5-b57d88334ac5', 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG'),
    ('faf83f3e-ef17-55d4-8eef-b321c1e51805', 'TICH_PHAN')
ON CONFLICT (question_id, knowledge_id) DO NOTHING;
COMMIT;
